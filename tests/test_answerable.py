import uuid

import pytest

from footnote.retrieval.hybrid import Hit
from footnote.retrieval.search import Threshold, answerable

THRESHOLD = Threshold(min_rerank_score=0.2, max_vector_distance=0.55)


def hit(
    rerank_score: float | None = None, vector_distance: float | None = None, chunk_id: int = 1
) -> Hit:
    return Hit(
        chunk_id=chunk_id,
        document_id=uuid.uuid4(),
        filename="notes.md",
        heading_path=None,
        page_from=None,
        page_to=None,
        text="text",
        vector_rank=1 if vector_distance is not None else None,
        vector_distance=vector_distance,
        text_rank=None,
        text_score=None,
        rrf_score=0.016,
        rerank_score=rerank_score,
    )


@pytest.mark.parametrize(
    ("best", "expected"), [(0.91, True), (0.2, True), (0.19, False), (0.0, False)]
)
def test_after_reranking_the_best_rerank_score_decides(best: float, expected: bool) -> None:
    hits = [hit(rerank_score=best, vector_distance=0.9), hit(rerank_score=0.05, chunk_id=2)]

    assert answerable(hits, reranked=True, threshold=THRESHOLD) is expected


def test_a_close_vector_does_not_save_a_low_rerank_score() -> None:
    hits = [hit(rerank_score=0.1, vector_distance=0.1)]

    assert answerable(hits, reranked=True, threshold=THRESHOLD) is False


@pytest.mark.parametrize(
    ("distances", "expected"),
    [([0.7, 0.4], True), ([0.55], True), ([0.56, 0.8], False), ([None, 0.6], False)],
)
def test_without_reranking_the_closest_vector_decides(
    distances: list[float | None], expected: bool
) -> None:
    hits = [hit(vector_distance=value, chunk_id=index) for index, value in enumerate(distances)]

    assert answerable(hits, reranked=False, threshold=THRESHOLD) is expected


def test_without_reranking_or_vectors_nothing_is_answerable() -> None:
    hits = [hit(vector_distance=None)]

    assert answerable(hits, reranked=False, threshold=THRESHOLD) is False


@pytest.mark.parametrize("reranked", [True, False])
def test_no_hits_are_never_answerable(reranked: bool) -> None:
    assert answerable([], reranked=reranked, threshold=THRESHOLD) is False
