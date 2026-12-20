import pytest

from footnote.eval.metrics import (
    Located,
    SearchRecord,
    SweepRow,
    best_row,
    first_relevant_rank,
    mrr_at,
    percentile,
    recall_at,
    refusals,
    says_answerable,
    sweep_distance,
    sweep_rerank,
)
from footnote.eval.questions import Question
from footnote.retrieval.search import Threshold


class Hit:
    def __init__(self, filename: str, heading_path: str | None = None) -> None:
        self.filename = filename
        self.heading_path = heading_path


QUESTION = Question.model_validate(
    {
        "id": "a-01",
        "question": "Why?",
        "answerable": True,
        "kind": "concept",
        "sources": [{"file": "a/README.md", "heading": "Tracing"}],
        "points": ["Because"],
    }
)


def record(
    rank: int | None,
    answerable: bool = True,
    reranked: bool = True,
    rerank: float | None = None,
    distance: float | None = None,
) -> SearchRecord:
    return SearchRecord(
        question_id="q",
        kind="concept" if answerable else "unanswerable",
        answerable=answerable,
        rank=rank,
        reranked=reranked,
        best_rerank_score=rerank,
        min_vector_distance=distance,
        timings_ms={"embed": 1.0, "search": 2.0, "rerank": 3.0},
    )


def test_the_rank_of_the_first_relevant_hit_counts_from_one() -> None:
    hits: list[Located] = [
        Hit("a-README.md", "A > Stack"),
        Hit("b-README.md", "B > Tracing"),
        Hit("a-README.md", "A > Tracing"),
        Hit("a-README.md", "A > Tracing"),
    ]

    assert first_relevant_rank(QUESTION, hits) == 3


def test_no_relevant_hit_has_no_rank() -> None:
    assert first_relevant_rank(QUESTION, [Hit("a-README.md", "A > Stack")]) is None


def test_recall_counts_answerable_questions_found_in_the_first_k() -> None:
    records = [record(1), record(5), record(6), record(None), record(None, answerable=False)]

    assert recall_at(records, 5) == 0.5
    assert recall_at(records, 10) == 0.75


def test_mrr_averages_one_over_the_rank_and_zero_past_k() -> None:
    records = [record(1), record(2), record(11), record(None), record(3, answerable=False)]

    assert mrr_at(records, 10) == pytest.approx((1 + 0.5 + 0 + 0) / 4)


def test_metrics_of_no_answerable_question_are_zero() -> None:
    assert recall_at([record(None, answerable=False)], 5) == 0.0
    assert mrr_at([], 10) == 0.0


@pytest.mark.parametrize(
    ("reranked", "rerank", "distance", "expected"),
    [
        (True, 0.2, None, True),
        (True, 0.19, 0.1, False),
        (True, None, 0.1, False),
        (False, 0.9, 0.55, True),
        (False, None, 0.56, False),
        (False, None, None, False),
    ],
)
def test_the_answerable_decision_matches_the_service(
    reranked: bool, rerank: float | None, distance: float | None, expected: bool
) -> None:
    item = record(1, reranked=reranked, rerank=rerank, distance=distance)

    assert says_answerable(item, Threshold(0.2, 0.55)) is expected


def test_refusals_count_right_and_wrong_ones() -> None:
    records = [
        record(1, rerank=0.9),
        record(1, rerank=0.1),
        record(None, answerable=False, rerank=0.05),
        record(None, answerable=False, rerank=0.5),
    ]

    result = refusals(records, Threshold(0.2, 0.55))

    assert (result.correct, result.unanswerable) == (1, 2)
    assert (result.wrong, result.answerable) == (1, 2)
    assert result.accuracy == 0.5


def test_the_rerank_sweep_shows_each_limit() -> None:
    records = [
        record(1, rerank=0.9),
        record(1, rerank=0.3),
        record(None, answerable=False, rerank=0.15),
    ]

    rows = sweep_rerank(records, [0.1, 0.2, 0.5])

    assert [(row.limit, row.correct, row.wrong, row.accuracy) for row in rows] == [
        (0.1, 0, 0, pytest.approx(2 / 3)),
        (0.2, 1, 0, 1.0),
        (0.5, 1, 1, pytest.approx(2 / 3)),
    ]


def test_the_distance_sweep_ignores_reranking() -> None:
    records = [
        record(1, distance=0.4),
        record(None, answerable=False, distance=0.6),
    ]

    rows = sweep_distance(records, [0.5, 0.7])

    assert [(row.correct, row.wrong) for row in rows] == [(1, 0), (0, 0)]


def sweep(limit: float, correct: int, wrong: int) -> SweepRow:
    return SweepRow(
        limit=limit,
        correct=correct,
        unanswerable=5,
        wrong=wrong,
        answerable=41,
        accuracy=(correct + 41 - wrong) / 46,
    )


def test_the_best_limit_has_the_highest_accuracy() -> None:
    rows = [sweep(0.1, 0, 0), sweep(0.3, 3, 1), sweep(0.5, 4, 6)]

    best = best_row(rows)

    assert best is not None
    assert best.limit == 0.3


def test_between_equal_accuracies_the_best_limit_refuses_fewer_answerable_questions() -> None:
    rows = [sweep(0.2, 1, 0), sweep(0.3, 2, 1), sweep(0.4, 3, 2)]

    best = best_row(rows)

    assert best is not None
    assert best.limit == 0.2


def test_no_rows_no_best_limit() -> None:
    assert best_row([]) is None


def test_percentiles_use_the_nearest_rank() -> None:
    values = [float(value) for value in range(1, 101)]

    assert percentile(values, 50) == 50.0
    assert percentile(values, 95) == 95.0
    assert percentile([7.0], 95) == 7.0
    assert percentile([], 50) is None
