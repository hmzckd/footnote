import httpx2
from httpx2 import AsyncClient
from sqlalchemy.ext.asyncio import AsyncEngine

from footnote import __version__
from footnote.config import Settings
from footnote.models.switchyard import SwitchyardClient
from footnote.worker.worker import Worker
from tests.database.conftest import NOTES, client_for, make_worker, new_collection, upload
from tests.support.clock import ShiftedClock
from tests.support.fake_openai import FakeOpenAI


async def test_health_reports_the_version_and_no_warnings(api: AsyncClient) -> None:
    response = await api.get("/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "version": __version__,
        "embedding_model": "embed",
        "stale_documents": 0,
        "warnings": [],
    }


async def test_health_warns_about_documents_embedded_with_another_model(
    api: AsyncClient,
    engine: AsyncEngine,
    worker: Worker,
    fake: FakeOpenAI,
    clock: ShiftedClock,
    database_settings: Settings,
) -> None:
    key = await new_collection(api, "portfolio")
    await upload(api, key, "notes.md", NOTES)
    await upload(api, key, "other.md", b"# Other\n\nSomething else.")
    await worker.run_once()
    await worker.run_once()
    settings = database_settings.model_copy(update={"embedding_model": "embed-v2"})

    async with client_for(settings) as changed:
        body = (await changed.get("/health")).json()
        assert body["stale_documents"] == 2
        assert body["warnings"] == [
            "2 documents were embedded with another model than embed-v2: embed (2). "
            "Run `footnote reindex`."
        ]

        await worker.queue.requeue(["ready", "failed"])
        embedder_v2 = SwitchyardClient(
            "http://switchyard/v1",
            "sk-sy-test",
            "embed-v2",
            5,
            httpx2.AsyncClient(transport=httpx2.ASGITransport(app=fake.app())),
        )
        worker_v2 = make_worker(engine, embedder_v2, clock)
        await worker_v2.run_once()
        await worker_v2.run_once()
        await embedder_v2.close()

        body = (await changed.get("/health")).json()
        assert (body["stale_documents"], body["warnings"]) == (0, [])


async def test_health_answers_503_when_the_database_is_down() -> None:
    settings = Settings(
        _env_file=None, database_url="postgresql+psycopg://footnote:footnote@127.0.0.1:9/footnote"
    )

    async with client_for(settings) as client:
        response = await client.get("/health")

    assert response.status_code == 503
    assert response.json()["code"] == "database_unavailable"
