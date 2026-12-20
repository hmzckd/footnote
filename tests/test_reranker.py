from collections.abc import AsyncIterator
from typing import Any

import httpx2
import pytest

from footnote.models.rerank import SwitchyardReranker
from footnote.models.switchyard import ModelError
from tests.support.fake_openai import FakeOpenAI

DOCUMENTS = [
    "Deploys use one Docker image.",
    "Orders are locked with FOR UPDATE.",
    "Payments are retried three times.",
]


@pytest.fixture
def fake() -> FakeOpenAI:
    return FakeOpenAI()


def reranker_for(fake: FakeOpenAI, timeout_seconds: float = 5) -> SwitchyardReranker:
    transport = httpx2.ASGITransport(app=fake.app())
    return SwitchyardReranker(
        base_url="http://switchyard/v1",
        api_key="sk-sy-test",
        model="rerank",
        timeout_seconds=timeout_seconds,
        http_client=httpx2.AsyncClient(transport=transport),
    )


@pytest.fixture
async def reranker(fake: FakeOpenAI) -> AsyncIterator[SwitchyardReranker]:
    reranker = reranker_for(fake)
    yield reranker
    await reranker.close()


async def test_scores_come_back_in_the_order_of_the_documents(
    reranker: SwitchyardReranker, fake: FakeOpenAI
) -> None:
    scores = await reranker.rerank("How are orders locked?", DOCUMENTS)

    assert scores == [0.0, 0.75, 0.25]
    request = fake.rerank_requests[0]
    assert request["model"] == "rerank"
    assert request["query"] == "How are orders locked?"
    assert request["documents"] == DOCUMENTS
    assert "top_n" not in request
    assert request["authorization"] == "Bearer sk-sy-test"


@pytest.mark.parametrize(
    ("status", "retryable"), [(429, True), (502, True), (503, True), (400, False), (403, False)]
)
async def test_an_error_from_switchyard_is_a_model_error(
    reranker: SwitchyardReranker, fake: FakeOpenAI, status: int, retryable: bool
) -> None:
    fake.rerank_failures.append(status)

    with pytest.raises(ModelError, match=str(status)) as raised:
        await reranker.rerank("question", DOCUMENTS)

    assert raised.value.retryable is retryable


@pytest.mark.parametrize(
    "results",
    [
        [{"index": 0, "relevance_score": 0.9}, {"index": 1, "relevance_score": 0.5}],
        [
            {"index": 0, "relevance_score": 0.9},
            {"index": 0, "relevance_score": 0.5},
            {"index": 2, "relevance_score": 0.1},
        ],
        [
            {"index": 0, "relevance_score": 0.9},
            {"index": 1, "relevance_score": 0.5},
            {"index": 3, "relevance_score": 0.1},
        ],
    ],
    ids=["a document without a score", "a document scored twice", "an index out of range"],
)
async def test_an_answer_that_does_not_score_every_document_once_is_refused(
    reranker: SwitchyardReranker, fake: FakeOpenAI, results: list[dict[str, Any]]
) -> None:
    fake.rerank_results = results

    with pytest.raises(ModelError, match="every document"):
        await reranker.rerank("question", DOCUMENTS)


@pytest.mark.parametrize("score", [-3.2, 1.5])
async def test_a_score_outside_zero_to_one_is_refused(
    reranker: SwitchyardReranker, fake: FakeOpenAI, score: float
) -> None:
    fake.rerank_results = [
        {"index": 0, "relevance_score": score},
        {"index": 1, "relevance_score": 0.5},
        {"index": 2, "relevance_score": 0.1},
    ]

    with pytest.raises(ModelError, match="between 0 and 1") as raised:
        await reranker.rerank("question", DOCUMENTS)

    assert raised.value.retryable is False


async def test_a_slow_reranker_times_out(fake: FakeOpenAI) -> None:
    fake.rerank_delay_seconds = 1.0
    reranker = reranker_for(fake, timeout_seconds=0.1)

    with pytest.raises(ModelError, match="timed out") as raised:
        await reranker.rerank("question", DOCUMENTS)

    assert raised.value.retryable is True
    await reranker.close()


async def test_an_unreachable_switchyard_is_a_model_error() -> None:
    reranker = SwitchyardReranker("http://127.0.0.1:9/v1", "key", "rerank", 2)

    with pytest.raises(ModelError) as raised:
        await reranker.rerank("question", DOCUMENTS)

    assert raised.value.retryable is True
    await reranker.close()
