import hashlib
import uuid
from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from footnote.db.models import Document


@dataclass(frozen=True)
class Upload:
    collection_id: uuid.UUID
    filename: str
    content_type: str
    content: bytes


class DocumentStore:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self.sessions = sessions

    async def add(self, upload: Upload) -> tuple[Document, bool]:
        sha256 = hashlib.sha256(upload.content).digest()
        statement = (
            insert(Document)
            .values(
                id=uuid.uuid7(),
                collection_id=upload.collection_id,
                filename=upload.filename,
                content_type=upload.content_type,
                size_bytes=len(upload.content),
                sha256=sha256,
                content=upload.content,
            )
            .on_conflict_do_nothing(index_elements=["collection_id", "sha256"])
            .returning(Document)
        )
        async with self.sessions.begin() as session:
            created = await session.scalar(statement)
            if created is not None:
                return created, True
            existing = await session.scalar(
                select(Document).where(
                    Document.collection_id == upload.collection_id,
                    Document.sha256 == sha256,
                )
            )
            assert existing is not None
            return existing, False

    async def list(self, collection_id: uuid.UUID, limit: int, offset: int) -> Sequence[Document]:
        statement = (
            select(Document)
            .where(Document.collection_id == collection_id)
            .order_by(Document.created_at.desc(), Document.id.desc())
            .limit(limit)
            .offset(offset)
        )
        async with self.sessions() as session:
            return (await session.scalars(statement)).all()

    async def get(self, collection_id: uuid.UUID, document_id: uuid.UUID) -> Document | None:
        statement = select(Document).where(
            Document.collection_id == collection_id, Document.id == document_id
        )
        async with self.sessions() as session:
            return await session.scalar(statement)

    async def delete(self, collection_id: uuid.UUID, document_id: uuid.UUID) -> bool:
        statement = (
            delete(Document)
            .where(Document.collection_id == collection_id, Document.id == document_id)
            .returning(Document.id)
        )
        async with self.sessions.begin() as session:
            return await session.scalar(statement) is not None

    async def other_embedding_models(self, model: str) -> dict[str, int]:
        statement = (
            select(Document.embedding_model, func.count())
            .where(Document.embedding_model.is_not(None), Document.embedding_model != model)
            .group_by(Document.embedding_model)
            .order_by(Document.embedding_model)
        )
        async with self.sessions() as session:
            rows = (await session.execute(statement)).all()
        return {name: count for name, count in rows if name is not None}

    async def count_by_status(self) -> dict[str, int]:
        statement = select(Document.status, func.count()).group_by(Document.status)
        async with self.sessions() as session:
            rows = (await session.execute(statement)).all()
        return {status: count for status, count in rows}

    async def oldest_due_seconds(self) -> float:
        waited = func.extract("epoch", func.now() - func.min(Document.next_attempt_at))
        statement = select(waited).where(
            Document.status == "queued", Document.next_attempt_at <= func.now()
        )
        async with self.sessions() as session:
            seconds = await session.scalar(statement)
        return float(seconds or 0.0)
