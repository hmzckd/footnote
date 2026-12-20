import uuid
from dataclasses import dataclass
from typing import Literal

from pgvector.sqlalchemy import Vector
from sqlalchemy import bindparam, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from footnote.models.switchyard import EMBEDDING_DIMENSIONS

IterativeScan = Literal["off", "strict_order", "relaxed_order"]

NEAREST_CHUNKS = text(
    """
    WITH nearest AS MATERIALIZED (
        SELECT id, embedding <=> :vector AS distance
        FROM chunks
        WHERE collection_id = :collection_id
        ORDER BY distance
        LIMIT :limit
    )
    SELECT c.id, c.document_id, d.filename, c.heading_path, c.page_from, c.page_to, c.text,
           n.distance
    FROM nearest n
    JOIN chunks c ON c.id = n.id
    JOIN documents d ON d.id = c.document_id
    ORDER BY n.distance + 0, c.id
    """
).bindparams(bindparam("vector", type_=Vector(EMBEDDING_DIMENSIONS)))

HNSW_SETTINGS = text(
    "SELECT set_config('hnsw.ef_search', :ef_search, true), "
    "set_config('hnsw.iterative_scan', :iterative_scan, true)"
)


@dataclass(frozen=True)
class HnswOptions:
    ef_search: int = 100
    iterative_scan: IterativeScan = "relaxed_order"


@dataclass(frozen=True)
class Hit:
    chunk_id: int
    document_id: uuid.UUID
    filename: str
    heading_path: str | None
    page_from: int | None
    page_to: int | None
    text: str
    vector_rank: int
    vector_distance: float


class VectorSearch:
    def __init__(self, sessions: async_sessionmaker[AsyncSession], options: HnswOptions) -> None:
        self.sessions = sessions
        self.options = options

    async def nearest(self, collection_id: uuid.UUID, vector: list[float], limit: int) -> list[Hit]:
        async with self.sessions.begin() as session:
            await session.execute(
                HNSW_SETTINGS,
                {
                    "ef_search": str(self.options.ef_search),
                    "iterative_scan": self.options.iterative_scan,
                },
            )
            rows = (
                await session.execute(
                    NEAREST_CHUNKS,
                    {"collection_id": collection_id, "vector": vector, "limit": limit},
                )
            ).all()
        return [
            Hit(
                chunk_id=row.id,
                document_id=row.document_id,
                filename=row.filename,
                heading_path=row.heading_path,
                page_from=row.page_from,
                page_to=row.page_to,
                text=row.text,
                vector_rank=rank,
                vector_distance=row.distance,
            )
            for rank, row in enumerate(rows, start=1)
        ]
