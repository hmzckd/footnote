import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import ColumnElement, and_, delete, func, insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from footnote.db.models import ChunkRecord, Document
from footnote.ingest.chunking import Chunk


@dataclass(frozen=True)
class Job:
    document_id: uuid.UUID
    collection_id: uuid.UUID
    content_type: str
    content: bytes
    lease: datetime


@dataclass(frozen=True)
class Result:
    chunks: list[Chunk]
    embeddings: list[list[float]]
    embedding_model: str
    chunker: str


class DocumentQueue:
    def __init__(self, sessions: async_sessionmaker[AsyncSession], lease: timedelta) -> None:
        self.sessions = sessions
        self.lease = lease

    async def claim(self) -> Job | None:
        next_document = (
            select(Document.id)
            .where(Document.status == "queued", Document.next_attempt_at <= func.now())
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
                locked_until=func.now() + self.lease,
            )
            .returning(
                Document.id,
                Document.collection_id,
                Document.content_type,
                Document.content,
                Document.locked_until,
            )
        )
        async with self.sessions.begin() as session:
            row = (await session.execute(statement)).one_or_none()
        if row is None:
            return None
        return Job(row.id, row.collection_id, row.content_type, row.content, row.locked_until)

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

    async def fail(self, job: Job, error: str) -> bool:
        async with self.sessions.begin() as session:
            failed = await session.scalar(
                update(Document)
                .where(self.owned(job))
                .values(status="failed", locked_until=None, error=error)
                .returning(Document.id)
            )
        return failed is not None
