import uuid
from dataclasses import dataclass

from pgvector.sqlalchemy import Vector
from sqlalchemy import bindparam, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from footnote.models.switchyard import EMBEDDING_DIMENSIONS
from footnote.retrieval.vector import HNSW_SETTINGS, HnswOptions

HYBRID_SEARCH = text(
    """
    WITH words AS (
        SELECT websearch_to_tsquery('english', :question)::text AS parsed
    ),
    terms AS (
        SELECT DISTINCT piece, piece::tsquery AS query
        FROM words, unnest(string_to_array(replace(parsed, ' | ', ' & '), ' & ')) AS piece
        WHERE piece <> '' AND piece NOT LIKE '!%'
    ),
    nearest AS MATERIALIZED (
        SELECT id, embedding <=> :vector AS distance
        FROM chunks
        WHERE collection_id = :collection_id
        ORDER BY distance
        LIMIT :vector_candidates
    ),
    vector_ranked AS (
        SELECT id, distance, row_number() OVER (ORDER BY distance + 0, id) AS rank
        FROM nearest
    ),
    term_hits AS MATERIALIZED (
        SELECT c.id, t.piece
        FROM chunks c
        JOIN terms t ON c.tsv @@ t.query
        WHERE c.collection_id = :collection_id AND :text_candidates > 0
    ),
    weights AS (
        SELECT h.piece, ln(1 + (s.total - count(*) + 0.5) / (count(*) + 0.5))::float8 AS idf
        FROM term_hits h,
             (SELECT count(*) AS total FROM chunks WHERE collection_id = :collection_id) AS s
        GROUP BY h.piece, s.total
    ),
    matching AS MATERIALIZED (
        SELECT h.id, sum(w.idf) AS score
        FROM term_hits h
        JOIN weights w ON w.piece = h.piece
        GROUP BY h.id
        ORDER BY score DESC, h.id
        LIMIT :text_candidates
    ),
    text_ranked AS (
        SELECT id, score, row_number() OVER (ORDER BY score DESC, id) AS rank
        FROM matching
    ),
    fused AS (
        SELECT coalesce(v.id, t.id) AS id,
               v.rank AS vector_rank, v.distance AS vector_distance,
               t.rank AS text_rank, t.score AS text_score,
               coalesce(1.0::float8 / (:rrf_k + v.rank), 0)
                 + coalesce(1.0::float8 / (:rrf_k + t.rank), 0) AS rrf_score
        FROM vector_ranked v
        FULL JOIN text_ranked t ON t.id = v.id
    )
    SELECT c.id, c.document_id, d.filename, c.heading_path, c.page_from, c.page_to, c.text,
           f.vector_rank, f.vector_distance, f.text_rank, f.text_score, f.rrf_score
    FROM fused f
    JOIN chunks c ON c.id = f.id
    JOIN documents d ON d.id = c.document_id
    ORDER BY f.rrf_score DESC, f.id
    LIMIT :limit
    """
).bindparams(bindparam("vector", type_=Vector(EMBEDDING_DIMENSIONS)))


@dataclass(frozen=True)
class Candidates:
    vector: int = 40
    text: int = 40
    rrf_k: int = 60


@dataclass(frozen=True)
class Hit:
    chunk_id: int
    document_id: uuid.UUID
    filename: str
    heading_path: str | None
    page_from: int | None
    page_to: int | None
    text: str
    vector_rank: int | None
    vector_distance: float | None
    text_rank: int | None
    text_score: float | None
    rrf_score: float
    rerank_score: float | None = None


class HybridSearch:
    def __init__(self, sessions: async_sessionmaker[AsyncSession], hnsw: HnswOptions) -> None:
        self.sessions = sessions
        self.hnsw = hnsw

    async def search(
        self,
        collection_id: uuid.UUID,
        question: str,
        vector: list[float] | None,
        candidates: Candidates,
        limit: int,
    ) -> list[Hit]:
        async with self.sessions.begin() as session:
            await session.execute(
                HNSW_SETTINGS,
                {
                    "ef_search": str(self.hnsw.ef_search),
                    "iterative_scan": self.hnsw.iterative_scan,
                },
            )
            rows = (
                await session.execute(
                    HYBRID_SEARCH,
                    {
                        "collection_id": collection_id,
                        "question": question,
                        "vector": vector,
                        "vector_candidates": candidates.vector if vector is not None else 0,
                        "text_candidates": candidates.text,
                        "rrf_k": candidates.rrf_k,
                        "limit": limit,
                    },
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
                vector_rank=row.vector_rank,
                vector_distance=row.vector_distance,
                text_rank=row.text_rank,
                text_score=row.text_score,
                rrf_score=row.rrf_score,
            )
            for row in rows
        ]
