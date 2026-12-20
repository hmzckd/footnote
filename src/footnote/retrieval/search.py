import logging
import time
import uuid
from dataclasses import dataclass, field, replace
from typing import Literal

from footnote.models.rerank import Reranker
from footnote.models.switchyard import Embedder, ModelError
from footnote.retrieval.hybrid import Candidates, Hit, HybridSearch

logger = logging.getLogger(__name__)

SearchMode = Literal["hybrid", "vector", "text"]
RerankState = Literal["reranked", "skipped", "failed"]


def query_text(question: str, instruction: str) -> str:
    if not instruction:
        return question
    return f"Instruct: {instruction}\nQuery:{question}"


def passage(hit: Hit) -> str:
    if hit.heading_path:
        return f"{hit.heading_path}\n\n{hit.text}"
    return hit.text


@dataclass(frozen=True)
class Threshold:
    min_rerank_score: float = 0.2
    max_vector_distance: float = 0.55


def answerable(hits: list[Hit], reranked: bool, threshold: Threshold) -> bool:
    if not hits:
        return False
    if reranked:
        best = hits[0].rerank_score
        return best is not None and best >= threshold.min_rerank_score
    distances = [hit.vector_distance for hit in hits if hit.vector_distance is not None]
    return bool(distances) and min(distances) <= threshold.max_vector_distance


@dataclass(frozen=True)
class SearchOptions:
    mode: SearchMode = "hybrid"
    candidates: Candidates = field(default_factory=Candidates)
    rerank_candidates: int = 30
    threshold: Threshold = field(default_factory=Threshold)

    def for_mode(self, mode: SearchMode) -> Candidates:
        if mode == "vector":
            return Candidates(self.candidates.vector, 0, self.candidates.rrf_k)
        if mode == "text":
            return Candidates(0, self.candidates.text, self.candidates.rrf_k)
        return self.candidates


@dataclass(frozen=True)
class SearchResult:
    mode: SearchMode
    rerank_model: str | None
    hits: list[Hit]
    reranked: bool
    rerank_failed: bool
    answerable: bool
    embed_ms: float
    search_ms: float
    rerank_ms: float


def milliseconds(started: float, finished: float) -> float:
    return round((finished - started) * 1000, 1)


class Searcher:
    def __init__(
        self,
        embedder: Embedder,
        hybrid: HybridSearch,
        instruction: str,
        options: SearchOptions,
        reranker: Reranker | None = None,
    ) -> None:
        self.embedder = embedder
        self.hybrid = hybrid
        self.instruction = instruction
        self.options = options
        self.reranker = reranker

    @property
    def embedding_model(self) -> str:
        return self.embedder.model

    async def search(
        self,
        collection_id: uuid.UUID,
        question: str,
        top_k: int,
        mode: SearchMode | None = None,
        rerank: bool = True,
    ) -> SearchResult:
        mode = mode or self.options.mode
        reranker = self.reranker if rerank else None
        started = time.perf_counter()
        vector = None
        if mode != "text":
            [vector] = await self.embedder.embed([query_text(question, self.instruction)])
        embedded = time.perf_counter()
        pool_size = top_k
        if reranker is not None:
            pool_size = max(top_k, self.options.rerank_candidates)
        pool = await self.hybrid.search(
            collection_id, question, vector, self.options.for_mode(mode), pool_size
        )
        searched = time.perf_counter()
        hits, state = await self.rerank(reranker, question, pool)
        reranked_at = time.perf_counter()
        hits = hits[:top_k]
        reranked = state == "reranked"
        return SearchResult(
            mode=mode,
            rerank_model=reranker.model if reranker is not None else None,
            hits=hits,
            reranked=reranked,
            rerank_failed=state == "failed",
            answerable=answerable(hits, reranked, self.options.threshold),
            embed_ms=milliseconds(started, embedded) if vector is not None else 0.0,
            search_ms=milliseconds(embedded, searched),
            rerank_ms=milliseconds(searched, reranked_at),
        )

    async def rerank(
        self, reranker: Reranker | None, question: str, pool: list[Hit]
    ) -> tuple[list[Hit], RerankState]:
        if reranker is None:
            return pool, "skipped"
        if not pool:
            return pool, "reranked"
        try:
            scores = await reranker.rerank(question, [passage(hit) for hit in pool])
        except ModelError as error:
            logger.warning("reranking failed, keeping the fused order: %s", error)
            return pool, "failed"
        order = sorted(range(len(pool)), key=lambda index: -scores[index])
        return [replace(pool[index], rerank_score=scores[index]) for index in order], "reranked"
