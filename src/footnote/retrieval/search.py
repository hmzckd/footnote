import time
import uuid
from dataclasses import dataclass

from footnote.models.switchyard import Embedder
from footnote.retrieval.vector import Hit, VectorSearch


def query_text(question: str, instruction: str) -> str:
    if not instruction:
        return question
    return f"Instruct: {instruction}\nQuery:{question}"


@dataclass(frozen=True)
class SearchResult:
    hits: list[Hit]
    embed_ms: float
    vector_ms: float


class Searcher:
    def __init__(self, embedder: Embedder, vectors: VectorSearch, instruction: str) -> None:
        self.embedder = embedder
        self.vectors = vectors
        self.instruction = instruction

    @property
    def embedding_model(self) -> str:
        return self.embedder.model

    async def search(self, collection_id: uuid.UUID, question: str, top_k: int) -> SearchResult:
        started = time.perf_counter()
        [vector] = await self.embedder.embed([query_text(question, self.instruction)])
        embedded = time.perf_counter()
        hits = await self.vectors.nearest(collection_id, vector, top_k)
        finished = time.perf_counter()
        return SearchResult(
            hits=hits,
            embed_ms=round((embedded - started) * 1000, 1),
            vector_ms=round((finished - embedded) * 1000, 1),
        )
