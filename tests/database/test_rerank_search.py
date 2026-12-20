import logging
from typing import Any

import pytest
from httpx2 import AsyncClient

from footnote.config import Settings
from footnote.models.rerank import SwitchyardReranker
from footnote.models.switchyard import SwitchyardClient
from footnote.worker.worker import Worker
from tests.database.conftest import client_for, new_collection
from tests.database.test_search_api import ready_collection, results, search
from tests.support.fake_openai import FakeOpenAI

LOCKED = "How are orders locked with FOR UPDATE so two buyers cannot take the last item?"
UNRELATED = "Which colour does the sky turn at sunset over the sea?"


def scores(*values: float) -> list[dict[str, Any]]:
    return [{"index": index, "relevance_score": value} for index, value in enumerate(values)]


def column(hits: list[dict[str, object]], name: str) -> list[object]:
    return [hit[name] for hit in hits]


def fused(hits: list[dict[str, object]]) -> list[float]:
    return [float(str(hit["rrf_score"])) for hit in hits]


async def test_the_reranker_decides_the_order(
    api: AsyncClient, worker: Worker, fake: FakeOpenAI
) -> None:
    key = await ready_collection(api, worker, "portfolio")
    fake.rerank_results = scores(0.1, 0.3, 0.9)

    body = await search(api, key, question=LOCKED)

    hits = results(body)
    assert column(hits, "rerank_score") == [0.9, 0.3, 0.1]
    assert fused(hits) == sorted(fused(hits))
    assert body["reranked"] is True
    assert body["rerank_model"] == "rerank"
    sent = fake.rerank_requests[0]
    assert sent["query"] == LOCKED
    assert sent["documents"][0].startswith("Locking\n\n# Locking\n\nOrders are locked")


async def test_equal_rerank_scores_keep_the_fused_order(
    api: AsyncClient, worker: Worker, fake: FakeOpenAI
) -> None:
    key = await ready_collection(api, worker, "portfolio")
    fake.rerank_results = scores(0.5, 0.5, 0.5)

    hits = results(await search(api, key, question=LOCKED))

    assert fused(hits) == sorted(fused(hits), reverse=True)


@pytest.mark.parametrize(
    ("pool", "top_k", "sent", "returned"), [(2, 1, 2, 1), (2, 3, 3, 3), (30, 5, 3, 3)]
)
async def test_the_reranker_sees_the_fused_pool_and_top_k_cuts_after_it(
    database_settings: Settings,
    api: AsyncClient,
    worker: Worker,
    fake: FakeOpenAI,
    embedder: SwitchyardClient,
    reranker: SwitchyardReranker,
    pool: int,
    top_k: int,
    sent: int,
    returned: int,
) -> None:
    key = await ready_collection(api, worker, "portfolio")
    settings = database_settings.model_copy(update={"rerank_candidates": pool})

    async with client_for(settings, embedder, reranker) as client:
        hits = results(await search(client, key, question=LOCKED, top_k=top_k))

    assert len(fake.rerank_requests[-1]["documents"]) == sent
    assert len(hits) == returned


async def test_one_result_is_the_rerankers_favourite(
    api: AsyncClient, worker: Worker, fake: FakeOpenAI
) -> None:
    key = await ready_collection(api, worker, "portfolio")
    fake.rerank_results = scores(0.1, 0.3, 0.9)

    everything = results(await search(api, key, question=LOCKED))
    best = results(await search(api, key, question=LOCKED, top_k=1))

    assert column(best, "chunk_id") == column(everything, "chunk_id")[:1]


@pytest.mark.parametrize(
    "breakage",
    [{"status": 503}, {"status": 403}, {"results": scores(-2.1, 0.4, 3.0)}],
    ids=["reranker down", "alias not allowed", "logits instead of probabilities"],
)
async def test_a_broken_reranker_falls_back_to_the_fused_order(
    api: AsyncClient,
    worker: Worker,
    fake: FakeOpenAI,
    caplog: pytest.LogCaptureFixture,
    breakage: dict[str, Any],
) -> None:
    key = await ready_collection(api, worker, "portfolio")
    if "status" in breakage:
        fake.rerank_failures.append(breakage["status"])
    else:
        fake.rerank_results = breakage["results"]

    with caplog.at_level(logging.WARNING):
        body = await search(api, key, question=LOCKED, top_k=2)

    hits = results(body)
    assert body["reranked"] is False
    assert column(hits, "rerank_score") == [None, None]
    assert fused(hits) == sorted(fused(hits), reverse=True)
    assert "reranking failed" in caplog.text


async def test_reranking_can_be_turned_off(
    database_settings: Settings,
    api: AsyncClient,
    worker: Worker,
    fake: FakeOpenAI,
    embedder: SwitchyardClient,
    reranker: SwitchyardReranker,
) -> None:
    key = await ready_collection(api, worker, "portfolio")
    settings = database_settings.model_copy(update={"rerank_model": ""})

    async with client_for(settings, embedder, reranker) as client:
        body = await search(client, key, question=LOCKED)

    assert fake.rerank_requests == []
    assert body["reranked"] is False
    assert body["rerank_model"] is None


@pytest.mark.parametrize(("question", "expected"), [(LOCKED, True), (UNRELATED, False)])
async def test_the_best_rerank_score_says_whether_there_is_an_answer(
    api: AsyncClient, worker: Worker, question: str, expected: bool
) -> None:
    key = await ready_collection(api, worker, "portfolio")

    body = await search(api, key, question=question)

    assert body["answerable"] is expected
    assert body["reranked"] is True


@pytest.mark.parametrize(("question", "expected"), [(LOCKED, True), (UNRELATED, False)])
async def test_without_the_reranker_the_vector_distance_says_it(
    api: AsyncClient, worker: Worker, fake: FakeOpenAI, question: str, expected: bool
) -> None:
    key = await ready_collection(api, worker, "portfolio")
    fake.rerank_failures.append(503)

    body = await search(api, key, question=question)

    assert body["answerable"] is expected
    assert body["reranked"] is False


async def test_an_empty_collection_is_not_answerable_and_skips_the_reranker(
    api: AsyncClient, fake: FakeOpenAI
) -> None:
    key = await new_collection(api, "empty")

    body = await search(api, key, question=LOCKED)

    assert results(body) == []
    assert body["answerable"] is False
    assert fake.rerank_requests == []


async def test_the_timings_show_the_rerank_step(api: AsyncClient, worker: Worker) -> None:
    key = await ready_collection(api, worker, "portfolio")

    timings = (await search(api, key, question=LOCKED))["timings_ms"]

    assert isinstance(timings, dict)
    assert set(timings) == {"embed", "search", "rerank"}
    assert timings["rerank"] > 0
