import asyncio
import logging
import time
from itertools import batched

from sqlalchemy.exc import InterfaceError, OperationalError

from footnote.ingest.chunking import ChunkingOptions
from footnote.ingest.prepare import embedding_text, prepare
from footnote.ingest.readers import NoText, UnreadableDocument
from footnote.metrics import WorkerMetrics, WorkResult
from footnote.models.switchyard import Embedder, ModelError
from footnote.worker.queue import DocumentQueue, Job, Result
from footnote.worker.retries import RetryPolicy

logger = logging.getLogger(__name__)

DATABASE_ERRORS = (OperationalError, InterfaceError)
MAX_DATABASE_WAIT_SECONDS = 30.0


class Worker:
    def __init__(
        self,
        queue: DocumentQueue,
        embedder: Embedder,
        chunking: ChunkingOptions,
        retries: RetryPolicy,
        batch_size: int,
        poll_seconds: float,
        metrics: WorkerMetrics | None = None,
    ) -> None:
        self.queue = queue
        self.embedder = embedder
        self.chunking = chunking
        self.retries = retries
        self.batch_size = batch_size
        self.poll_seconds = poll_seconds
        self.metrics = metrics or WorkerMetrics()

    async def embed(self, texts: list[str]) -> list[list[float]]:
        vectors: list[list[float]] = []
        for batch in batched(texts, self.batch_size, strict=False):
            started = time.perf_counter()
            vectors.extend(await self.embedder.embed(list(batch)))
            self.metrics.embedding.observe(time.perf_counter() - started)
        return vectors

    async def process(self, job: Job) -> WorkResult:
        try:
            chunks = await prepare(job.content, job.content_type, self.chunking)
            vectors = await self.embed([embedding_text(chunk) for chunk in chunks])
        except (NoText, UnreadableDocument) as error:
            return await self.fail(job, str(error))
        except ModelError as error:
            return await self.retry_or_fail(job, error)
        except Exception as error:
            logger.exception("document %s hit an unexpected error", job.document_id)
            return await self.fail(job, f"unexpected error: {error}")
        result = Result(chunks, vectors, self.embedder.model, self.chunking.method)
        if not await self.queue.complete(job, result):
            return self.dropped(job)
        logger.info("document %s ready with %d chunks", job.document_id, len(chunks))
        self.metrics.chunks.inc(len(chunks))
        return "ready"

    async def retry_or_fail(self, job: Job, error: ModelError) -> WorkResult:
        delay = self.retries.delay_after(job.attempts) if error.retryable else None
        if delay is None:
            return await self.fail(job, str(error))
        if not await self.queue.retry(job, str(error), delay):
            return self.dropped(job)
        logger.warning(
            "document %s attempt %d failed, retrying in %.0f s: %s",
            job.document_id,
            job.attempts,
            delay.total_seconds(),
            error,
        )
        return "retry"

    async def fail(self, job: Job, error: str) -> WorkResult:
        if not await self.queue.fail(job, error):
            return self.dropped(job)
        logger.warning("document %s failed: %s", job.document_id, error)
        return "failed"

    def dropped(self, job: Job) -> WorkResult:
        logger.warning(
            "document %s changed while it was processed; result dropped", job.document_id
        )
        return "dropped"

    async def run_once(self) -> bool:
        for released in await self.queue.release_expired(self.retries.max_attempts):
            logger.warning(
                "document %s: lease expired, now %s", released.document_id, released.status
            )
        job = await self.queue.claim()
        if job is None:
            return False
        started = time.perf_counter()
        result = await self.process(job)
        self.metrics.finished(result, time.perf_counter() - started)
        return True

    async def run_forever(self) -> None:
        logger.info("worker started")
        wait = self.poll_seconds
        while True:
            try:
                worked = await self.run_once()
            except DATABASE_ERRORS as error:
                logger.warning("database unavailable, retrying in %.1f s: %s", wait, error.orig)
                await asyncio.sleep(wait)
                wait = min(wait * 2, MAX_DATABASE_WAIT_SECONDS)
                continue
            if wait != self.poll_seconds:
                logger.info("database reachable again")
                wait = self.poll_seconds
            if not worked:
                await asyncio.sleep(self.poll_seconds)
