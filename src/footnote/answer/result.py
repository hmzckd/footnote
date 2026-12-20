import uuid
from dataclasses import dataclass, field

from footnote.models.chat import Completion
from footnote.retrieval.hybrid import Hit


@dataclass(frozen=True)
class Answer:
    id: uuid.UUID
    question: str
    text: str
    sources: list[Hit]
    citations: list[int]
    dropped_citations: int
    answerable: bool
    grounded: bool
    reranked: bool
    completion: Completion | None
    timings_ms: dict[str, float | None] = field(default_factory=dict)
