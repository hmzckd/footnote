import asyncio
import logging
from contextlib import suppress

import pytest
from httpx2 import AsyncClient
from sqlalchemy import text
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import AsyncEngine

from footnote.__main__ import reindex
from footnote.config import Settings
from footnote.models.switchyard import SwitchyardClient
from footnote.worker.queue import LEASE_EXPIRED, Released, Result
from footnote.worker.worker import Worker
from tests.database.conftest import (
    NOTES,
    RETRIES,
    make_queue,
    make_worker,
    new_collection,
    status_of,
    upload,
)
from tests.support.clock import ShiftedClock
from tests.support.fake_openai import FakeOpenAI
from tests.support.pdf import make_pdf


@pytest.mark.parametrize("status", [429, 500, 503])
async def test_a_temporary_switchyard_error_is_retried_ten_seconds_later(
    api: AsyncClient, worker: Worker, fake: FakeOpenAI, clock: ShiftedClock, status: int
) -> None:
    key = await new_collection(api, "portfolio")
    document_id = await upload(api, key, "notes.md", NOTES)
    fake.failures.append(status)

    await worker.run_once()

    document = await status_of(api, key, document_id)
    assert document["status"] == "queued"
    assert document["attempts"] == 1
    assert str(status) in str(document["error"])
    clock.advance(seconds=9)
    assert await worker.run_once() is False
    clock.advance(seconds=1)
    assert await worker.run_once() is True
    document = await status_of(api, key, document_id)
    assert (document["status"], document["attempts"], document["error"]) == ("ready", 2, None)


async def test_each_retry_waits_longer_and_the_fourth_failure_is_final(
    api: AsyncClient, worker: Worker, fake: FakeOpenAI, clock: ShiftedClock
) -> None:
    key = await new_collection(api, "portfolio")
    document_id = await upload(api, key, "notes.md", NOTES)
    fake.failures.extend([503] * 4)

    await worker.run_once()
    for wait in (10, 60, 300):
        clock.advance(seconds=wait - 1)
        assert await worker.run_once() is False
        clock.advance(seconds=1)
        assert await worker.run_once() is True

    document = await status_of(api, key, document_id)
    assert (document["status"], document["attempts"]) == ("failed", 4)
    assert len(fake.requests) == 4
    clock.advance(hours=1)
    assert await worker.run_once() is False


@pytest.mark.parametrize("status", [400, 401, 403])
async def test_an_error_a_retry_cannot_fix_fails_at_once(
    api: AsyncClient, worker: Worker, fake: FakeOpenAI, clock: ShiftedClock, status: int
) -> None:
    key = await new_collection(api, "portfolio")
    document_id = await upload(api, key, "notes.md", NOTES)
    fake.failures.append(status)

    await worker.run_once()

    document = await status_of(api, key, document_id)
    assert (document["status"], document["attempts"]) == ("failed", 1)
    clock.advance(minutes=10)
    assert await worker.run_once() is False


async def test_a_crashed_workers_document_is_taken_back_after_its_lease(
    api: AsyncClient, engine: AsyncEngine, worker: Worker, clock: ShiftedClock
) -> None:
    key = await new_collection(api, "portfolio")
    document_id = await upload(api, key, "notes.md", NOTES)
    crashed = await make_queue(engine, clock).claim()
    assert crashed is not None

    assert await worker.run_once() is False
    clock.advance(minutes=10, seconds=1)
    assert await worker.run_once() is True

    document = await status_of(api, key, document_id)
    assert (document["status"], document["attempts"]) == ("ready", 2)
    late = Result([], [], "embed", "structured")
    assert await worker.queue.complete(crashed, late) is False
    assert (await status_of(api, key, document_id))["chunk_count"] == 2


async def test_a_document_whose_worker_keeps_dying_fails_after_four_attempts(
    api: AsyncClient, worker: Worker, clock: ShiftedClock
) -> None:
    key = await new_collection(api, "portfolio")
    document_id = await upload(api, key, "notes.md", NOTES)

    released: list[Released] = []
    for _ in range(RETRIES.max_attempts):
        assert await worker.queue.claim() is not None
        clock.advance(minutes=11)
        released += await worker.queue.release_expired(RETRIES.max_attempts)

    assert [item.status for item in released] == ["queued", "queued", "queued", "failed"]
    document = await status_of(api, key, document_id)
    assert (document["status"], document["attempts"]) == ("failed", 4)
    assert document["error"] == LEASE_EXPIRED


class BreaksOnSomeTexts:
    model = "embed"

    def __init__(self, inner: SwitchyardClient) -> None:
        self.inner = inner

    async def embed(self, texts: list[str]) -> list[list[float]]:
        if any("explode" in text for text in texts):
            raise RuntimeError("bug in the embedder")
        return await self.inner.embed(texts)


async def test_an_unexpected_error_fails_only_that_document(
    api: AsyncClient, engine: AsyncEngine, embedder: SwitchyardClient, clock: ShiftedClock
) -> None:
    worker = make_worker(engine, BreaksOnSomeTexts(embedder), clock)
    key = await new_collection(api, "portfolio")
    broken = await upload(api, key, "broken.md", b"# Broken\n\nThis will explode.")
    fine = await upload(api, key, "notes.md", NOTES)

    assert await worker.run_once() is True
    assert await worker.run_once() is True

    broken_document = await status_of(api, key, broken)
    assert broken_document["status"] == "failed"
    assert broken_document["error"] == "unexpected error: bug in the embedder"
    assert (await status_of(api, key, fine))["status"] == "ready"


async def test_the_worker_waits_out_a_database_outage(
    api: AsyncClient,
    worker: Worker,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO, logger="footnote.worker")
    key = await new_collection(api, "portfolio")
    document_id = await upload(api, key, "notes.md", NOTES)
    release = worker.queue.release_expired
    outages = 2

    async def unreachable_at_first(max_attempts: int) -> list[Released]:
        nonlocal outages
        if outages:
            outages -= 1
            raise OperationalError("UPDATE documents", {}, ConnectionRefusedError("refused"))
        return await release(max_attempts)

    monkeypatch.setattr(worker.queue, "release_expired", unreachable_at_first)
    task = asyncio.create_task(worker.run_forever())
    try:
        for _ in range(250):
            if (await status_of(api, key, document_id))["status"] == "ready":
                break
            await asyncio.sleep(0.02)
    finally:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task

    assert (await status_of(api, key, document_id))["status"] == "ready"
    assert caplog.text.count("database unavailable") == 2
    assert caplog.text.count("database reachable again") == 1


async def test_reindex_queues_ready_and_failed_documents_again(
    api: AsyncClient,
    engine: AsyncEngine,
    worker: Worker,
    database_settings: Settings,
) -> None:
    key = await new_collection(api, "portfolio")
    notes = await upload(api, key, "notes.md", NOTES)
    scan = await upload(api, key, "scan.pdf", make_pdf("", ""))
    await worker.run_once()
    await worker.run_once()

    assert await reindex(database_settings, only_failed=True) == 1
    assert (await status_of(api, key, notes))["status"] == "ready"
    await worker.run_once()
    assert await reindex(database_settings, only_failed=False) == 2

    for document_id in (notes, scan):
        document = await status_of(api, key, document_id)
        assert (document["status"], document["attempts"], document["error"]) == ("queued", 0, None)
    async with engine.connect() as connection:
        assert await connection.scalar(text("SELECT count(*) FROM chunks")) == 2
    await worker.run_once()
    await worker.run_once()
    assert (await status_of(api, key, notes))["status"] == "ready"
    assert (await status_of(api, key, scan))["status"] == "failed"
    async with engine.connect() as connection:
        assert await connection.scalar(text("SELECT count(*) FROM chunks")) == 2
