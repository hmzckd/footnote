import httpx2
from httpx2 import AsyncClient

from footnote.metrics import WorkerMetrics, serve_metrics
from footnote.worker.worker import Worker
from tests.database.conftest import NOTES, new_collection, upload
from tests.support.fake_openai import FakeOpenAI
from tests.support.pdf import make_pdf
from tests.support.prometheus import value


def sample(worker: Worker, name: str, **labels: str) -> float | None:
    return worker.metrics.registry.get_sample_value(name, labels)


async def test_a_ready_document_counts_its_chunks_and_time(
    api: AsyncClient, worker: Worker
) -> None:
    key = await new_collection(api, "portfolio")
    await upload(api, key, "notes.md", NOTES)

    await worker.run_once()

    assert sample(worker, "footnote_documents_processed_total", result="ready") == 1
    assert sample(worker, "footnote_chunks_embedded_total") == 2
    assert sample(worker, "footnote_processing_seconds_count", result="ready") == 1
    assert sample(worker, "footnote_embedding_batch_seconds_count") == 1
    assert sample(worker, "footnote_documents_processed_total", result="failed") == 0


async def test_a_retry_and_a_final_failure_are_told_apart(
    api: AsyncClient, worker: Worker, fake: FakeOpenAI
) -> None:
    key = await new_collection(api, "portfolio")
    await upload(api, key, "a.md", b"# A\n\nOne.\n")
    await upload(api, key, "b.md", b"# B\n\nTwo.\n")
    fake.failures.extend([503, 400])

    await worker.run_once()
    await worker.run_once()

    assert sample(worker, "footnote_documents_processed_total", result="retry") == 1
    assert sample(worker, "footnote_documents_processed_total", result="failed") == 1
    assert sample(worker, "footnote_chunks_embedded_total") == 0


async def test_an_unreadable_file_fails_without_an_embedding_call(
    api: AsyncClient, worker: Worker
) -> None:
    key = await new_collection(api, "portfolio")
    await upload(api, key, "scan.pdf", make_pdf("", ""))

    await worker.run_once()

    assert sample(worker, "footnote_documents_processed_total", result="failed") == 1
    assert sample(worker, "footnote_embedding_batch_seconds_count") == 0


async def test_the_worker_serves_its_metrics_over_http() -> None:
    metrics = WorkerMetrics()
    metrics.finished("ready", 1.5)

    server = serve_metrics(metrics.registry, "127.0.0.1", 0)
    try:
        port = server.server_port
        async with httpx2.AsyncClient() as client:
            response = await client.get(f"http://127.0.0.1:{port}/metrics")
    finally:
        server.shutdown()
        server.server_close()

    assert response.status_code == 200
    assert value(response.text, "footnote_documents_processed_total", result="ready") == 1
