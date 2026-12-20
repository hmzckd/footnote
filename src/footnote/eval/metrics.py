import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Protocol

from footnote.eval.questions import Question
from footnote.retrieval.search import Threshold


class Located(Protocol):
    @property
    def filename(self) -> str: ...

    @property
    def heading_path(self) -> str | None: ...


@dataclass(frozen=True)
class SearchRecord:
    question_id: str
    kind: str
    answerable: bool
    rank: int | None
    reranked: bool
    best_rerank_score: float | None
    min_vector_distance: float | None
    timings_ms: dict[str, float]


@dataclass(frozen=True)
class Refusals:
    correct: int
    unanswerable: int
    wrong: int
    answerable: int

    @property
    def accuracy(self) -> float:
        total = self.unanswerable + self.answerable
        if total == 0:
            return 0.0
        return (self.correct + self.answerable - self.wrong) / total


@dataclass(frozen=True)
class SweepRow:
    limit: float
    correct: int
    unanswerable: int
    wrong: int
    answerable: int
    accuracy: float


def first_relevant_rank(question: Question, hits: Sequence[Located]) -> int | None:
    for rank, hit in enumerate(hits, start=1):
        if question.is_relevant(hit.filename, hit.heading_path):
            return rank
    return None


def answerable_records(records: Sequence[SearchRecord]) -> list[SearchRecord]:
    return [record for record in records if record.answerable]


def recall_at(records: Sequence[SearchRecord], k: int) -> float:
    asked = answerable_records(records)
    if not asked:
        return 0.0
    found = sum(1 for record in asked if record.rank is not None and record.rank <= k)
    return found / len(asked)


def mrr_at(records: Sequence[SearchRecord], k: int) -> float:
    asked = answerable_records(records)
    if not asked:
        return 0.0
    total = sum(1 / record.rank for record in asked if record.rank is not None and record.rank <= k)
    return total / len(asked)


def says_answerable(record: SearchRecord, threshold: Threshold) -> bool:
    if record.reranked:
        score = record.best_rerank_score
        return score is not None and score >= threshold.min_rerank_score
    distance = record.min_vector_distance
    return distance is not None and distance <= threshold.max_vector_distance


def count_refusals(
    records: Sequence[SearchRecord], decide: Callable[[SearchRecord], bool]
) -> Refusals:
    unanswerable = [record for record in records if not record.answerable]
    answerable = answerable_records(records)
    return Refusals(
        correct=sum(1 for record in unanswerable if not decide(record)),
        unanswerable=len(unanswerable),
        wrong=sum(1 for record in answerable if not decide(record)),
        answerable=len(answerable),
    )


def refusals(records: Sequence[SearchRecord], threshold: Threshold) -> Refusals:
    return count_refusals(records, lambda record: says_answerable(record, threshold))


def sweep_row(limit: float, result: Refusals) -> SweepRow:
    return SweepRow(
        limit=limit,
        correct=result.correct,
        unanswerable=result.unanswerable,
        wrong=result.wrong,
        answerable=result.answerable,
        accuracy=result.accuracy,
    )


def sweep_rerank(records: Sequence[SearchRecord], limits: Sequence[float]) -> list[SweepRow]:
    def decide(limit: float) -> Callable[[SearchRecord], bool]:
        return lambda record: (
            record.best_rerank_score is not None and record.best_rerank_score >= limit
        )

    return [sweep_row(limit, count_refusals(records, decide(limit))) for limit in limits]


def sweep_distance(records: Sequence[SearchRecord], limits: Sequence[float]) -> list[SweepRow]:
    def decide(limit: float) -> Callable[[SearchRecord], bool]:
        return lambda record: (
            record.min_vector_distance is not None and record.min_vector_distance <= limit
        )

    return [sweep_row(limit, count_refusals(records, decide(limit))) for limit in limits]


def best_row(rows: Sequence[SweepRow]) -> SweepRow | None:
    if not rows:
        return None
    return max(rows, key=lambda row: (row.accuracy, -row.wrong))


def percentile(values: Sequence[float], share: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    index = max(math.ceil(share / 100 * len(ordered)) - 1, 0)
    return ordered[index]
