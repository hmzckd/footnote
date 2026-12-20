import time
import uuid
from dataclasses import dataclass

from footnote.answer.citations import check_citations
from footnote.answer.prompt import NOT_FOUND, build_messages
from footnote.answer.result import Answer
from footnote.answer.store import QueryStore
from footnote.models.chat import ChatModel, Completion
from footnote.models.switchyard import ModelError
from footnote.retrieval.hybrid import Hit
from footnote.retrieval.search import Searcher


class AnswerFailed(Exception):
    pass


@dataclass(frozen=True)
class AnswerOptions:
    sources: int = 5
    max_tokens: int = 700
    temperature: float = 0.0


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

    async def answer(self, collection_id: uuid.UUID, question: str) -> Answer:
        started = time.perf_counter()
        found = await self.searcher.search(collection_id, question, self.options.sources)
        sources: list[Hit] = []
        completion = None
        text, citations, dropped = NOT_FOUND, [], 0
        answer_started = time.perf_counter()
        if found.answerable:
            sources = found.hits
            completion = await self.complete(question, sources)
            checked = check_citations(completion.text, len(sources))
            text, citations, dropped = checked.text, checked.citations, checked.dropped
        finished = time.perf_counter()
        answer = Answer(
            id=uuid.uuid7(),
            question=question,
            text=text,
            sources=sources,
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
                "answer": milliseconds(answer_started, finished) if completion else 0.0,
                "total": milliseconds(started, finished),
            },
        )
        await self.store.save(collection_id, answer)
        return answer

    async def complete(self, question: str, sources: list[Hit]) -> Completion:
        messages = build_messages(question, sources)
        try:
            return await self.chat.complete(
                messages, self.options.max_tokens, self.options.temperature
            )
        except ModelError as error:
            raise AnswerFailed(str(error)) from error

    @property
    def chat_model(self) -> str:
        return self.chat.model
