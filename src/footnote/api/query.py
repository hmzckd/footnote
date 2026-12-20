import uuid

from fastapi import APIRouter, Request
from pydantic import BaseModel, ConfigDict

from footnote.answer.answerer import Answerer, AnswerFailed
from footnote.api.auth import CollectionDep
from footnote.api.search import Question
from footnote.models.switchyard import ModelError
from footnote.problems import Problem

router = APIRouter()


class QueryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: Question


class Source(BaseModel):
    id: int
    chunk_id: int
    document_id: uuid.UUID
    filename: str
    heading_path: str | None
    page_from: int | None
    page_to: int | None
    text: str
    rerank_score: float | None


class Usage(BaseModel):
    prompt_tokens: int
    completion_tokens: int


class Timings(BaseModel):
    embed: float
    search: float
    rerank: float
    answer: float
    total: float


class QueryResponse(BaseModel):
    id: uuid.UUID
    question: str
    answer: str
    answerable: bool
    grounded: bool
    citations: list[int]
    dropped_citations: int
    reranked: bool
    sources: list[Source]
    chat_model: str | None
    usage: Usage | None
    timings_ms: Timings


@router.post("/query")
async def query(body: QueryRequest, collection: CollectionDep, request: Request) -> QueryResponse:
    answerer: Answerer | None = request.app.state.answerer
    if answerer is None:
        detail = "Set FOOTNOTE_SWITCHYARD_KEY so that questions can be answered."
        raise Problem(503, "answer_unavailable", detail)
    try:
        answer = await answerer.answer(collection.id, body.question)
    except AnswerFailed as error:
        raise Problem(502, "answer_failed", str(error)) from error
    except ModelError as error:
        raise Problem(502, "embedding_failed", str(error)) from error
    completion = answer.completion
    return QueryResponse(
        id=answer.id,
        question=answer.question,
        answer=answer.text,
        answerable=answer.answerable,
        grounded=answer.grounded,
        citations=answer.citations,
        dropped_citations=answer.dropped_citations,
        reranked=answer.reranked,
        sources=[
            Source(
                id=number,
                chunk_id=hit.chunk_id,
                document_id=hit.document_id,
                filename=hit.filename,
                heading_path=hit.heading_path,
                page_from=hit.page_from,
                page_to=hit.page_to,
                text=hit.text,
                rerank_score=hit.rerank_score,
            )
            for number, hit in enumerate(answer.sources, start=1)
        ],
        chat_model=completion.model if completion else None,
        usage=Usage(
            prompt_tokens=completion.prompt_tokens,
            completion_tokens=completion.completion_tokens,
        )
        if completion
        else None,
        timings_ms=Timings(**answer.timings_ms),
    )
