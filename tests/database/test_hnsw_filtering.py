import random
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from pgvector.sqlalchemy import Vector
from sqlalchemy import bindparam, text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from footnote.models.switchyard import EMBEDDING_DIMENSIONS
from footnote.retrieval.hybrid import HYBRID_SEARCH
from footnote.retrieval.vector import HNSW_SETTINGS

BIG = uuid.UUID("00000000-0000-7000-8000-00000000000a")
SMALL = uuid.UUID("00000000-0000-7000-8000-00000000000b")
TOTAL_CHUNKS = 1200
BIG_CHUNKS = 960

FILL = [
    """
    INSERT INTO collections (id, name, key_hash)
    VALUES (:big, 'big', decode(repeat('aa', 32), 'hex')),
           (:small, 'small', decode(repeat('bb', 32), 'hex'))
    """,
    """
    INSERT INTO documents (id, collection_id, filename, content_type, size_bytes, sha256, content)
    VALUES (:big, :big, 'big.md', 'text/markdown', 1, decode(repeat('01', 32), 'hex'), 'a'),
           (:small, :small, 'small.md', 'text/markdown', 1, decode(repeat('02', 32), 'hex'), 'b')
    """,
    """
    INSERT INTO chunks (document_id, collection_id, ordinal, text, token_count, embedding)
    SELECT owner, owner, g, 'chunk ' || g, 2,
           (SELECT array_agg(random() - 0.5) FROM generate_series(1, 1024) WHERE g > 0)::vector
    FROM generate_series(1, :total) AS g,
         LATERAL (SELECT CASE WHEN g <= :big_chunks THEN CAST(:big AS uuid)
                              ELSE CAST(:small AS uuid) END AS owner) AS o
    """,
]

EXPLAIN = text("EXPLAIN (COSTS OFF) " + HYBRID_SEARCH.text).bindparams(
    bindparam("vector", type_=Vector(EMBEDDING_DIMENSIONS))
)

INDEX_ORDER = text(
    """
    SELECT embedding <=> :vector AS distance
    FROM chunks
    WHERE collection_id = :collection_id
    ORDER BY distance
    LIMIT :limit
    """
).bindparams(bindparam("vector", type_=Vector(EMBEDDING_DIMENSIONS)))


def random_vector() -> list[float]:
    return [random.gauss(0, 1) for _ in range(EMBEDDING_DIMENSIONS)]


def vectors_only(vector: list[float]) -> dict[str, object]:
    return {
        "collection_id": SMALL,
        "question": "",
        "vector": vector,
        "vector_candidates": 40,
        "text_candidates": 0,
        "rrf_k": 60,
        "limit": 40,
    }


@asynccontextmanager
async def forced_hnsw(engine: AsyncEngine) -> AsyncIterator[AsyncConnection]:
    parameters = {"big": BIG, "small": SMALL, "total": TOTAL_CHUNKS, "big_chunks": BIG_CHUNKS}
    async with engine.connect() as connection:
        transaction = await connection.begin()
        for statement in FILL:
            await connection.execute(text(statement), parameters)
        await connection.execute(text("DROP INDEX ix_chunks_collection_id"))
        await connection.execute(text("SET LOCAL enable_seqscan = off"))
        try:
            yield connection
        finally:
            await transaction.rollback()


async def test_a_filtered_hnsw_search_needs_iterative_scan(engine: AsyncEngine) -> None:
    search = vectors_only(random_vector())
    found: dict[str, int] = {}
    async with forced_hnsw(engine) as connection:
        plan = "\n".join((await connection.execute(EXPLAIN, search)).scalars())
        for mode in ("off", "strict_order", "relaxed_order"):
            await connection.execute(HNSW_SETTINGS, {"ef_search": "40", "iterative_scan": mode})
            found[mode] = len((await connection.execute(HYBRID_SEARCH, search)).all())

    assert "ix_chunks_embedding" in plan
    assert found["off"] < 20
    assert found["strict_order"] == found["relaxed_order"] == 40


async def test_relaxed_order_results_are_sorted_again(engine: AsyncEngine) -> None:
    mixed = unsorted = 0
    async with forced_hnsw(engine) as connection:
        relaxed = {"ef_search": "40", "iterative_scan": "relaxed_order"}
        await connection.execute(HNSW_SETTINGS, relaxed)
        for _ in range(20):
            search = vectors_only(random_vector())
            from_index = list((await connection.execute(INDEX_ORDER, search)).scalars())
            rows = await connection.execute(HYBRID_SEARCH, search)
            returned = [row.vector_distance for row in rows]
            mixed += from_index != sorted(from_index)
            unsorted += returned != sorted(returned)

    assert mixed > 0
    assert unsorted == 0
