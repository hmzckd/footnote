import time
import uuid
from dataclasses import dataclass, field
from typing import Literal

from footnote.models.switchyard import Embedder
from footnote.retrieval.hybrid import Candidates, Hit, HybridSearch

SearchMode = Literal["hybrid", "vector", "text"]


def query_text(question: str, instruction: str) -> str:
    if not instruction:
        return question
    return f"Instruct: {instruction}\nQuery:{question}"


@dataclass(frozen=True)
class SearchOptions:
    mode: SearchMode = "hybrid"
    candidates: Candidates = field(default_factory=Candidates)

    def for_mode(self) -> Candidates:
        if self.mode == "vector":
            return Candidates(self.candidates.vector, 0, self.candidates.rrf_k)
        if self.mode == "text":
            return Candidates(0, self.candidates.text, self.candidates.rrf_k)
        return self.candidates


@dataclass(frozen=True)
class SearchResult:
    hits: list[Hit]
    embed_ms: float
    search_ms: float


class Searcher:
    def __init__(
        self,
        embedder: Embedder,
        hybrid: HybridSearch,
        instruction: str,
        options: SearchOptions,
    ) -> None:
        self.embedder = embedder
        self.hybrid = hybrid
        self.instruction = instruction
        self.options = options

    @property
    def embedding_model(self) -> str:
        return self.embedder.model

    @property
    def mode(self) -> SearchMode:
        return self.options.mode

    async def search(self, collection_id: uuid.UUID, question: str, top_k: int) -> SearchResult:
        started = time.perf_counter()
        vector = None
        if self.options.mode != "text":
            [vector] = await self.embedder.embed([query_text(question, self.instruction)])
        embedded = time.perf_counter()
        hits = await self.hybrid.search(
            collection_id, question, vector, self.options.for_mode(), top_k
        )
        finished = time.perf_counter()
        return SearchResult(
            hits=hits,
            embed_ms=round((embedded - started) * 1000, 1) if vector is not None else 0.0,
            search_ms=round((finished - embedded) * 1000, 1),
        )
