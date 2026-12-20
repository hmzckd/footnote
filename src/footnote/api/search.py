import uuid
from typing import Annotated

from fastapi import APIRouter, Request
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from footnote.api.auth import CollectionDep
from footnote.models.switchyard import ModelError
from footnote.problems import Problem
from footnote.retrieval.search import Searcher

router = APIRouter()

Question = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]


class SearchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: Question
    top_k: int = Field(default=10, ge=1, le=40)


class SearchHit(BaseModel):
    chunk_id: int
    document_id: uuid.UUID
    filename: str
    heading_path: str | None
    page_from: int | None
    page_to: int | None
    text: str
    vector_rank: int
    vector_distance: float


class Timings(BaseModel):
    embed: float
    vector: float


class SearchResponse(BaseModel):
    question: str
    embedding_model: str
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
    try:
        result = await searcher.search(collection.id, body.question, body.top_k)
    except ModelError as error:
        raise Problem(502, "embedding_failed", str(error)) from error
    return SearchResponse(
        question=body.question,
        embedding_model=searcher.embedding_model,
        results=[SearchHit(**vars(hit)) for hit in result.hits],
        timings_ms=Timings(embed=result.embed_ms, vector=result.vector_ms),
    )
