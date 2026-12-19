import asyncio
from collections.abc import AsyncIterator
from datetime import timedelta

import httpx2
import pytest
from httpx2 import AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from footnote.db.session import session_factory
from footnote.ingest.chunking import ChunkingOptions
from footnote.models.switchyard import SwitchyardClient
from footnote.worker.queue import DocumentQueue
from footnote.worker.worker import Worker
from tests.database.conftest import bearer, new_collection
from tests.support.fake_openai import FakeOpenAI
from tests.support.pdf import make_pdf

NOTES = b"# Locking\n\nOrders are locked with FOR UPDATE.\n\n## Retry\n\nThree attempts.\n"


@pytest.fixture
def fake() -> FakeOpenAI:
    return FakeOpenAI()


@pytest.fixture
async def embedder(fake: FakeOpenAI) -> AsyncIterator[SwitchyardClient]:
    client = SwitchyardClient(
        "http://switchyard/v1",
        "sk-sy-test",
        "embed",
        5,
        httpx2.AsyncClient(transport=httpx2.ASGITransport(app=fake.app())),
    )
    yield client
    await client.close()


def make_worker(engine: AsyncEngine, embedder: SwitchyardClient) -> Worker:
    queue = DocumentQueue(session_factory(engine), timedelta(minutes=10))
    return Worker(queue, embedder, ChunkingOptions(), batch_size=32, poll_seconds=0.01)


@pytest.fixture
def worker(engine: AsyncEngine, embedder: SwitchyardClient) -> Worker:
    return make_worker(engine, embedder)


async def upload(api: AsyncClient, key: str, name: str, content: bytes) -> str:
    response = await api.post("/documents", files={"file": (name, content)}, headers=bearer(key))
    assert response.status_code == 202
    document_id: str = response.json()["id"]
    return document_id


async def status_of(api: AsyncClient, key: str, document_id: str) -> dict[str, object]:
    response = await api.get(f"/documents/{document_id}", headers=bearer(key))
    body: dict[str, object] = response.json()
    return body


async def test_a_queued_document_becomes_ready_with_its_chunks(
    api: AsyncClient, engine: AsyncEngine, worker: Worker
) -> None:
    key = await new_collection(api, "portfolio")
    document_id = await upload(api, key, "notes.md", NOTES)

    assert await worker.run_once() is True
    assert await worker.run_once() is False

    document = await status_of(api, key, document_id)
    assert document["status"] == "ready"
    assert document["attempts"] == 1
    assert document["chunk_count"] == 2
    async with engine.connect() as connection:
        rows = (
            await connection.execute(
                text(
                    "SELECT ordinal, heading_path, vector_dims(embedding) AS dims, "
                    "tsv::text AS tsv FROM chunks ORDER BY ordinal"
                )
            )
        ).all()
        stored = (
            await connection.execute(text("SELECT embedding_model, chunker FROM documents"))
        ).one()
    assert [(row.ordinal, row.heading_path, row.dims) for row in rows] == [
        (0, "Locking", 1024),
        (1, "Locking > Retry", 1024),
    ]
    assert "'lock'" in rows[0].tsv
    assert tuple(stored) == ("embed", "structured")


async def test_the_heading_path_is_embedded_with_the_text(
    api: AsyncClient, worker: Worker, fake: FakeOpenAI
) -> None:
    key = await new_collection(api, "portfolio")
    await upload(api, key, "notes.md", NOTES)

    await worker.run_once()

    assert fake.embedded_texts()[1] == "Locking > Retry\n\n## Retry\n\nThree attempts."


async def test_chunks_are_embedded_in_batches(
    api: AsyncClient, worker: Worker, fake: FakeOpenAI
) -> None:
    key = await new_collection(api, "portfolio")
    sections = "\n\n".join(f"## Section {number}\n\nBody {number}." for number in range(70))
    await upload(api, key, "long.md", f"# Long\n\n{sections}".encode())

    await worker.run_once()

    assert [len(request["input"]) for request in fake.requests] == [32, 32, 6]


async def test_an_unreadable_pdf_fails_with_its_reason(
    api: AsyncClient, engine: AsyncEngine, worker: Worker, fake: FakeOpenAI
) -> None:
    key = await new_collection(api, "portfolio")
    document_id = await upload(api, key, "scan.pdf", make_pdf("", ""))

    await worker.run_once()

    document = await status_of(api, key, document_id)
    assert document["status"] == "failed"
    assert "no text layer" in str(document["error"])
    assert fake.requests == []


async def test_a_switchyard_error_fails_the_document(
    api: AsyncClient, worker: Worker, fake: FakeOpenAI
) -> None:
    key = await new_collection(api, "portfolio")
    document_id = await upload(api, key, "notes.md", NOTES)
    fake.failures.append(503)

    await worker.run_once()

    document = await status_of(api, key, document_id)
    assert document["status"] == "failed"
    assert "embedding request failed" in str(document["error"])


async def test_two_workers_never_process_the_same_document(
    api: AsyncClient, engine: AsyncEngine, embedder: SwitchyardClient, fake: FakeOpenAI
) -> None:
    key = await new_collection(api, "portfolio")
    for number in range(12):
        await upload(
            api, key, f"doc{number}.md", f"# Doc {number}\n\nUnique body {number}.".encode()
        )
    fake.delay_seconds = 0.02
    workers = [make_worker(engine, embedder) for _ in range(2)]

    async def drain(worker: Worker) -> int:
        processed = 0
        while await worker.run_once():
            processed += 1
        return processed

    counts = await asyncio.gather(*(drain(worker) for worker in workers))

    assert sum(counts) == 12
    assert len(fake.embedded_texts()) == 12
    assert len(set(fake.embedded_texts())) == 12
    async with engine.connect() as connection:
        ready = await connection.scalar(
            text("SELECT count(*) FROM documents WHERE status = 'ready' AND attempts = 1")
        )
    assert ready == 12


async def test_a_document_deleted_while_processing_leaves_no_chunks(
    api: AsyncClient, engine: AsyncEngine, worker: Worker, fake: FakeOpenAI
) -> None:
    key = await new_collection(api, "portfolio")
    document_id = await upload(api, key, "notes.md", NOTES)

    async def delete_it(body: dict[str, object]) -> None:
        await api.delete(f"/documents/{document_id}", headers=bearer(key))

    fake.on_embed = delete_it

    await worker.run_once()

    async with engine.connect() as connection:
        assert await connection.scalar(text("SELECT count(*) FROM chunks")) == 0


async def test_deleting_a_document_deletes_its_chunks(
    api: AsyncClient, engine: AsyncEngine, worker: Worker
) -> None:
    key = await new_collection(api, "portfolio")
    document_id = await upload(api, key, "notes.md", NOTES)
    await worker.run_once()

    await api.delete(f"/documents/{document_id}", headers=bearer(key))

    async with engine.connect() as connection:
        assert await connection.scalar(text("SELECT count(*) FROM chunks")) == 0
