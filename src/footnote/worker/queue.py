import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import ColumnElement, and_, case, delete, insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from footnote.clock import Clock
from footnote.db.models import ChunkRecord, Document
from footnote.ingest.chunking import Chunk

LEASE_EXPIRED = "The worker processing this document stopped before it finished."


@dataclass(frozen=True)
class Job:
    document_id: uuid.UUID
    collection_id: uuid.UUID
    content_type: str
    content: bytes
    attempts: int
    lease: datetime


@dataclass(frozen=True)
class Result:
    chunks: list[Chunk]
    embeddings: list[list[float]]
    embedding_model: str
    chunker: str


@dataclass(frozen=True)
class Released:
    document_id: uuid.UUID
    status: str


class DocumentQueue:
    def __init__(
        self, sessions: async_sessionmaker[AsyncSession], lease: timedelta, clock: Clock
    ) -> None:
        self.sessions = sessions
        self.lease = lease
        self.clock = clock

    async def release_expired(self, max_attempts: int) -> list[Released]:
        now = self.clock.now()
        exhausted = Document.attempts >= max_attempts
        statement = (
            update(Document)
            .where(Document.status == "processing", Document.locked_until < now)
            .values(
                status=case((exhausted, "failed"), else_="queued"),
                next_attempt_at=now,
                locked_until=None,
                error=LEASE_EXPIRED,
            )
            .returning(Document.id, Document.status)
        )
        async with self.sessions.begin() as session:
            rows = (await session.execute(statement)).all()
        return [Released(row.id, row.status) for row in rows]

    async def claim(self) -> Job | None:
        now = self.clock.now()
        next_document = (
            select(Document.id)
            .where(Document.status == "queued", Document.next_attempt_at <= now)
            .order_by(Document.next_attempt_at, Document.id)
            .limit(1)
            .with_for_update(skip_locked=True)
            .scalar_subquery()
        )
        statement = (
            update(Document)
            .where(Document.id == next_document)
            .values(
                status="processing",
                attempts=Document.attempts + 1,
                locked_until=now + self.lease,
            )
            .returning(
                Document.id,
                Document.collection_id,
                Document.content_type,
                Document.content,
                Document.attempts,
                Document.locked_until,
            )
        )
        async with self.sessions.begin() as session:
            row = (await session.execute(statement)).one_or_none()
        if row is None:
            return None
        return Job(
            row.id, row.collection_id, row.content_type, row.content, row.attempts, row.locked_until
        )

    def owned(self, job: Job) -> ColumnElement[bool]:
        return and_(
            Document.id == job.document_id,
            Document.status == "processing",
            Document.locked_until == job.lease,
        )

    async def complete(self, job: Job, result: Result) -> bool:
        async with self.sessions.begin() as session:
            finished = await session.scalar(
                update(Document)
                .where(self.owned(job))
                .values(
                    status="ready",
                    locked_until=None,
                    error=None,
                    chunk_count=len(result.chunks),
                    embedding_model=result.embedding_model,
                    chunker=result.chunker,
                )
                .returning(Document.id)
            )
            if finished is None:
                return False
            await session.execute(
                delete(ChunkRecord).where(ChunkRecord.document_id == job.document_id)
            )
            await session.execute(
                insert(ChunkRecord),
                [
                    {
                        "document_id": job.document_id,
                        "collection_id": job.collection_id,
                        "ordinal": chunk.ordinal,
                        "text": chunk.text,
                        "token_count": chunk.token_count,
                        "page_from": chunk.page_from,
                        "page_to": chunk.page_to,
                        "heading_path": chunk.heading_path,
                        "embedding": vector,
                    }
                    for chunk, vector in zip(result.chunks, result.embeddings, strict=True)
                ],
            )
        return True

    async def retry(self, job: Job, error: str, delay: timedelta) -> bool:
        async with self.sessions.begin() as session:
            queued = await session.scalar(
                update(Document)
                .where(self.owned(job))
                .values(
                    status="queued",
                    next_attempt_at=self.clock.now() + delay,
                    locked_until=None,
                    error=error,
                )
                .returning(Document.id)
            )
        return queued is not None

    async def fail(self, job: Job, error: str) -> bool:
        async with self.sessions.begin() as session:
            failed = await session.scalar(
                update(Document)
                .where(self.owned(job))
                .values(status="failed", locked_until=None, error=error)
                .returning(Document.id)
            )
        return failed is not None

    async def requeue(self, statuses: Sequence[str]) -> int:
        statement = (
            update(Document)
            .where(Document.status.in_(statuses))
            .values(
                status="queued",
                attempts=0,
                next_attempt_at=self.clock.now(),
                locked_until=None,
                error=None,
            )
            .returning(Document.id)
        )
        async with self.sessions.begin() as session:
            return len((await session.execute(statement)).all())
