import asyncio

from httpx2 import AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from footnote.models.switchyard import SwitchyardClient
from footnote.worker.worker import Worker
from tests.database.conftest import NOTES, bearer, make_worker, new_collection, status_of, upload
from tests.support.clock import ShiftedClock
from tests.support.fake_openai import FakeOpenAI
from tests.support.pdf import make_pdf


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
    assert document["attempts"] == 1
    assert "no text layer" in str(document["error"])
    assert fake.requests == []


async def test_two_workers_never_process_the_same_document(
    api: AsyncClient,
    engine: AsyncEngine,
    embedder: SwitchyardClient,
    fake: FakeOpenAI,
    clock: ShiftedClock,
) -> None:
    key = await new_collection(api, "portfolio")
    for number in range(12):
        await upload(
            api, key, f"doc{number}.md", f"# Doc {number}\n\nUnique body {number}.".encode()
        )
    fake.delay_seconds = 0.02
    workers = [make_worker(engine, embedder, clock) for _ in range(2)]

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
