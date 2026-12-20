import pytest
from httpx2 import AsyncClient

from footnote.config import Settings
from footnote.models.rerank import SwitchyardReranker
from footnote.models.switchyard import SwitchyardClient
from footnote.worker.worker import Worker
from tests.database.conftest import bearer, client_for, new_collection
from tests.database.test_rerank_search import LOCKED, column
from tests.database.test_search_api import ready_collection, results, search
from tests.support.fake_openai import FakeOpenAI


async def test_a_request_can_skip_the_reranker(
    api: AsyncClient, worker: Worker, fake: FakeOpenAI
) -> None:
    key = await ready_collection(api, worker, "portfolio")

    body = await search(api, key, question=LOCKED, rerank=False)

    assert fake.rerank_requests == []
    assert body["reranked"] is False
    assert body["rerank_model"] is None
    assert column(results(body), "rerank_score") == [None, None, None]


async def test_a_request_can_search_by_text_alone(
    api: AsyncClient, worker: Worker, fake: FakeOpenAI
) -> None:
    key = await ready_collection(api, worker, "portfolio")
    embedded = len(fake.requests)

    body = await search(api, key, question=LOCKED, mode="text", rerank=False)

    assert len(fake.requests) == embedded
    assert body["mode"] == "text"
    hits = results(body)
    assert hits
    assert set(column(hits, "vector_rank")) == {None}


async def test_a_request_can_search_by_vector_alone(api: AsyncClient, worker: Worker) -> None:
    key = await ready_collection(api, worker, "portfolio")

    body = await search(api, key, question=LOCKED, mode="vector")

    assert body["mode"] == "vector"
    assert body["reranked"] is True
    assert set(column(results(body), "text_rank")) == {None}


async def test_without_overrides_the_settings_decide(api: AsyncClient, worker: Worker) -> None:
    key = await ready_collection(api, worker, "portfolio")

    body = await search(api, key, question=LOCKED)

    assert body["mode"] == "hybrid"
    assert body["reranked"] is True


async def test_asking_for_the_reranker_when_it_is_off_is_not_an_error(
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
        body = await search(client, key, question=LOCKED, rerank=True)

    assert fake.rerank_requests == []
    assert body["reranked"] is False


@pytest.mark.parametrize(
    "body",
    [
        {"question": "q", "mode": "keyword"},
        {"question": "q", "rerank": "maybe"},
    ],
)
async def test_an_unknown_override_is_refused(api: AsyncClient, body: dict[str, object]) -> None:
    key = await new_collection(api, "portfolio")

    response = await api.post("/search", json=body, headers=bearer(key))

    assert response.status_code == 422
