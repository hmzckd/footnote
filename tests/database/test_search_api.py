import pytest
from httpx2 import AsyncClient
from sqlalchemy.ext.asyncio import AsyncEngine

from footnote.config import Settings
from footnote.models.switchyard import SwitchyardClient
from footnote.worker.worker import Worker
from tests.database.conftest import bearer, client_for, new_collection, upload
from tests.support.fake_openai import FakeOpenAI

LOCKING = (
    b"# Locking\n\nOrders are locked with FOR UPDATE so two buyers cannot take the last item.\n"
)
RETRIES = b"# Retries\n\nFailed payments are retried three times with a growing pause.\n"
DEPLOY = b"# Deploy\n\nThe service ships as one Docker image and starts with docker compose.\n"


async def ready_collection(api: AsyncClient, worker: Worker, name: str) -> str:
    key = await new_collection(api, name)
    for filename, content in (
        ("locking.md", LOCKING),
        ("retries.md", RETRIES),
        ("deploy.md", DEPLOY),
    ):
        await upload(api, key, filename, content)
    while await worker.run_once():
        pass
    return key


async def search(api: AsyncClient, key: str, **body: object) -> dict[str, object]:
    response = await api.post("/search", json=body, headers=bearer(key))
    assert response.status_code == 200, response.text
    result: dict[str, object] = response.json()
    return result


def results(body: dict[str, object]) -> list[dict[str, object]]:
    hits = body["results"]
    assert isinstance(hits, list)
    return hits


async def test_the_closest_chunk_comes_first(api: AsyncClient, worker: Worker) -> None:
    key = await ready_collection(api, worker, "portfolio")

    body = await search(api, key, question="How are orders locked so buyers cannot take the item?")

    hits = results(body)
    assert [hit["filename"] for hit in hits] == ["locking.md", "retries.md", "deploy.md"]
    assert [hit["vector_rank"] for hit in hits] == [1, 2, 3]
    distances = [float(str(hit["vector_distance"])) for hit in hits]
    assert distances == sorted(distances)
    assert hits[0]["heading_path"] == "Locking"
    assert body["embedding_model"] == "embed"


async def test_a_search_never_returns_another_collections_chunks(
    api: AsyncClient, worker: Worker
) -> None:
    mine = await ready_collection(api, worker, "mine")
    await ready_collection(api, worker, "theirs")
    my_documents = await api.get("/documents", headers=bearer(mine))
    my_ids = {document["id"] for document in my_documents.json()["data"]}

    hits = results(await search(api, mine, question="How are orders locked?", top_k=40))

    assert len(hits) == 3
    assert {hit["document_id"] for hit in hits} <= my_ids


async def test_top_k_limits_the_results(api: AsyncClient, worker: Worker) -> None:
    key = await ready_collection(api, worker, "portfolio")

    hits = results(await search(api, key, question="Which docker image and compose file?", top_k=1))

    assert [hit["filename"] for hit in hits] == ["deploy.md"]


async def test_the_question_is_embedded_as_asked_by_default(
    api: AsyncClient, worker: Worker, fake: FakeOpenAI
) -> None:
    key = await ready_collection(api, worker, "portfolio")

    await search(api, key, question="  How are orders locked?  ")

    assert fake.requests[-1]["input"] == ["How are orders locked?"]


async def test_an_instruction_can_be_put_before_the_question(
    api: AsyncClient,
    worker: Worker,
    fake: FakeOpenAI,
    database_settings: Settings,
    embedder: SwitchyardClient,
) -> None:
    key = await ready_collection(api, worker, "portfolio")
    instruction = "Given a question, retrieve passages that answer it"
    settings = database_settings.model_copy(update={"query_instruction": instruction})

    async with client_for(settings, embedder) as instructed:
        await search(instructed, key, question="How are orders locked?")

    assert fake.requests[-1]["input"] == [f"Instruct: {instruction}\nQuery:How are orders locked?"]


@pytest.mark.parametrize(
    "body",
    [
        {"question": ""},
        {"question": "   "},
        {"question": "q", "top_k": 0},
        {"question": "q", "top_k": 41},
    ],
)
async def test_an_invalid_search_is_refused(api: AsyncClient, body: dict[str, object]) -> None:
    key = await new_collection(api, "portfolio")

    response = await api.post("/search", json=body, headers=bearer(key))

    assert response.status_code == 422


async def test_search_needs_a_collection_key(api: AsyncClient) -> None:
    response = await api.post("/search", json={"question": "q"})

    assert response.status_code == 401


async def test_a_switchyard_error_answers_502(api: AsyncClient, fake: FakeOpenAI) -> None:
    key = await new_collection(api, "portfolio")
    fake.failures.append(503)

    response = await api.post("/search", json={"question": "q"}, headers=bearer(key))

    assert response.status_code == 502
    assert response.json()["code"] == "embedding_failed"


async def test_search_without_a_switchyard_key_answers_503(
    database_settings: Settings, engine: AsyncEngine
) -> None:
    async with client_for(database_settings) as client:
        key = await new_collection(client, "portfolio")
        response = await client.post("/search", json={"question": "q"}, headers=bearer(key))

    assert response.status_code == 503
    assert response.json()["code"] == "search_unavailable"
