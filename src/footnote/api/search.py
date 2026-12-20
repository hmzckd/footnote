import uuid
from typing import Annotated

from fastapi import APIRouter, Request
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from footnote.api.auth import CollectionDep
from footnote.metrics import ApiMetrics
from footnote.models.switchyard import ModelError
from footnote.problems import Problem
from footnote.retrieval.search import Searcher, SearchMode

router = APIRouter()

Question = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]


class SearchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: Question
    top_k: int = Field(default=5, ge=1, le=40)
    mode: SearchMode | None = None
    rerank: bool = True


class SearchHit(BaseModel):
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
    rerank_score: float | None


class Timings(BaseModel):
    embed: float
    search: float
    rerank: float


class SearchResponse(BaseModel):
    question: str
    mode: SearchMode
    embedding_model: str
    rerank_model: str | None
    reranked: bool
    answerable: bool
    results: list[SearchHit]
    timings_ms: Timings


@router.post("/search")
async def search(
    body: SearchRequest, collection: CollectionDep, request: Request
) -> SearchResponse:
    searcher: Searcher | None = request.app.state.searcher
    if searcher is None:
        detail = "Set FOOTNOTE_SWITCHYARD_KEY so that questions can be embedded."
        raise Problem(503, "search_unavailable", detail)
    metrics: ApiMetrics = request.app.state.metrics
    try:
        result = await searcher.search(
            collection.id, body.question, body.top_k, body.mode, body.rerank
        )
    except ModelError as error:
        metrics.model_failed("embed")
        raise Problem(502, "embedding_failed", str(error)) from error
    metrics.searched("search", result)
    return SearchResponse(
        question=body.question,
        mode=result.mode,
        embedding_model=searcher.embedding_model,
        rerank_model=result.rerank_model,
        reranked=result.reranked,
        answerable=result.answerable,
        results=[SearchHit(**vars(hit)) for hit in result.hits],
        timings_ms=Timings(embed=result.embed_ms, search=result.search_ms, rerank=result.rerank_ms),
    )
