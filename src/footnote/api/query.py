import uuid
from collections.abc import AsyncIterator

from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict

from footnote.answer.answerer import Answerer, AnswerFailed, Draft
from footnote.answer.result import Answer
from footnote.api.auth import CollectionDep
from footnote.api.search import Question
from footnote.metrics import ApiMetrics
from footnote.models.chat import Delta
from footnote.models.switchyard import ModelError
from footnote.problems import Problem
from footnote.retrieval.hybrid import Hit

router = APIRouter()


class QueryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: Question
    stream: bool = False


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
    first_token: float | None
    answer: float
    total: float


class Summary(BaseModel):
    id: uuid.UUID
    answer: str
    answerable: bool
    grounded: bool
    citations: list[int]
    dropped_citations: int
    reranked: bool
    chat_model: str | None
    usage: Usage | None
    timings_ms: Timings


class QueryResponse(Summary):
    question: str
    sources: list[Source]


class SourcesEvent(BaseModel):
    id: uuid.UUID
    answerable: bool
    reranked: bool
    sources: list[Source]


class DeltaEvent(BaseModel):
    text: str


class ErrorEvent(BaseModel):
    code: str
    detail: str


def numbered(hits: list[Hit]) -> list[Source]:
    return [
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
        for number, hit in enumerate(hits, start=1)
    ]


def summary(answer: Answer) -> Summary:
    completion = answer.completion
    usage = None
    if completion is not None:
        usage = Usage(
            prompt_tokens=completion.prompt_tokens,
            completion_tokens=completion.completion_tokens,
        )
    return Summary(
        id=answer.id,
        answer=answer.text,
        answerable=answer.answerable,
        grounded=answer.grounded,
        citations=answer.citations,
        dropped_citations=answer.dropped_citations,
        reranked=answer.reranked,
        chat_model=completion.model if completion else None,
        usage=usage,
        timings_ms=Timings.model_validate(answer.timings_ms),
    )


def sse(event: str, data: BaseModel) -> str:
    return f"event: {event}\ndata: {data.model_dump_json()}\n\n"


async def events(answerer: Answerer, draft: Draft, metrics: ApiMetrics) -> AsyncIterator[str]:
    ended = False
    try:
        yield sse(
            "sources",
            SourcesEvent(
                id=draft.id,
                answerable=draft.found.answerable,
                reranked=draft.found.reranked,
                sources=numbered(draft.sources),
            ),
        )
        try:
            async for event in answerer.stream(draft):
                if isinstance(event, Delta):
                    yield sse("delta", DeltaEvent(text=event.text))
                else:
                    ended = True
                    metrics.answered(event)
                    yield sse("done", summary(event))
        except AnswerFailed as error:
            ended = True
            metrics.failed()
            yield sse("error", ErrorEvent(code="answer_failed", detail=str(error)))
    finally:
        if not ended:
            metrics.abandoned()


@router.post("/query", response_model=None)
async def query(
    body: QueryRequest, collection: CollectionDep, request: Request
) -> QueryResponse | StreamingResponse:
    answerer: Answerer | None = request.app.state.answerer
    if answerer is None:
        detail = "Set FOOTNOTE_SWITCHYARD_KEY so that questions can be answered."
        raise Problem(503, "answer_unavailable", detail)
    metrics: ApiMetrics = request.app.state.metrics
    try:
        draft = await answerer.search(collection.id, body.question)
    except ModelError as error:
        metrics.model_failed("embed")
        raise Problem(502, "embedding_failed", str(error)) from error
    metrics.searched("query", draft.found)
    if body.stream:
        return StreamingResponse(
            events(answerer, draft, metrics),
            media_type="text/event-stream",
            headers={"cache-control": "no-cache", "x-accel-buffering": "no"},
        )
    try:
        answer = await answerer.answer(draft)
    except AnswerFailed as error:
        metrics.failed()
        raise Problem(502, "answer_failed", str(error)) from error
    metrics.answered(answer)
    return QueryResponse(
        **summary(answer).model_dump(),
        question=answer.question,
        sources=numbered(answer.sources),
    )
