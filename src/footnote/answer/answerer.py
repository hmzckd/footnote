import time
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass

from footnote.answer.citations import check_citations
from footnote.answer.prompt import NOT_FOUND, build_messages
from footnote.answer.result import Answer
from footnote.answer.store import QueryStore
from footnote.models.chat import ChatModel, Completion, Delta
from footnote.models.switchyard import ModelError
from footnote.retrieval.hybrid import Hit
from footnote.retrieval.search import Searcher, SearchResult


class AnswerFailed(Exception):
    pass


@dataclass(frozen=True)
class AnswerOptions:
    sources: int = 5
    max_tokens: int = 700
    temperature: float = 0.0
    repeat_rules: bool = True


@dataclass(frozen=True)
class Draft:
    id: uuid.UUID
    collection_id: uuid.UUID
    question: str
    found: SearchResult
    started: float

    @property
    def sources(self) -> list[Hit]:
        return self.found.hits if self.found.answerable else []


def milliseconds(started: float, finished: float) -> float:
    return round((finished - started) * 1000, 1)


class Answerer:
    def __init__(
        self, searcher: Searcher, chat: ChatModel, store: QueryStore, options: AnswerOptions
    ) -> None:
        self.searcher = searcher
        self.chat = chat
        self.store = store
        self.options = options

    async def search(self, collection_id: uuid.UUID, question: str) -> Draft:
        started = time.perf_counter()
        found = await self.searcher.search(collection_id, question, self.options.sources)
        return Draft(uuid.uuid7(), collection_id, question, found, started)

    async def answer(self, draft: Draft) -> Answer:
        asked = time.perf_counter()
        completion = None
        if draft.found.answerable:
            try:
                completion = await self.chat.complete(
                    build_messages(draft.question, draft.sources, self.options.repeat_rules),
                    self.options.max_tokens,
                    self.options.temperature,
                )
            except ModelError as error:
                raise AnswerFailed(str(error)) from error
        return await self.finish(draft, completion, asked, first_token=None)

    async def stream(self, draft: Draft) -> AsyncIterator[Delta | Answer]:
        asked = time.perf_counter()
        if not draft.found.answerable:
            yield Delta(NOT_FOUND)
            yield await self.finish(draft, None, asked, first_token=None)
            return
        messages = build_messages(draft.question, draft.sources, self.options.repeat_rules)
        first_token = None
        completion = None
        try:
            async for event in self.chat.stream(
                messages, self.options.max_tokens, self.options.temperature
            ):
                if isinstance(event, Delta):
                    if first_token is None:
                        first_token = time.perf_counter()
                    yield event
                else:
                    completion = event
        except ModelError as error:
            raise AnswerFailed(str(error)) from error
        yield await self.finish(draft, completion, asked, first_token)

    async def finish(
        self,
        draft: Draft,
        completion: Completion | None,
        asked: float,
        first_token: float | None,
    ) -> Answer:
        text, citations, dropped = NOT_FOUND, [], 0
        if completion is not None:
            checked = check_citations(completion.text, len(draft.sources))
            text, citations, dropped = checked.text, checked.citations, checked.dropped
        finished = time.perf_counter()
        found = draft.found
        answer = Answer(
            id=draft.id,
            question=draft.question,
            text=text,
            sources=draft.sources,
            citations=citations,
            dropped_citations=dropped,
            answerable=found.answerable,
            grounded=bool(citations),
            reranked=found.reranked,
            completion=completion,
            timings_ms={
                "embed": found.embed_ms,
                "search": found.search_ms,
                "rerank": found.rerank_ms,
                "first_token": milliseconds(draft.started, first_token) if first_token else None,
                "answer": milliseconds(asked, finished) if completion else 0.0,
                "total": milliseconds(draft.started, finished),
            },
        )
        await self.store.save(draft.collection_id, answer)
        return answer
