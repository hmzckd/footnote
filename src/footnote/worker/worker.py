import asyncio
import logging
from itertools import batched

from sqlalchemy.exc import InterfaceError, OperationalError

from footnote.ingest.chunking import ChunkingOptions
from footnote.ingest.prepare import embedding_text, prepare
from footnote.ingest.readers import NoText, UnreadableDocument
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
    ) -> None:
        self.queue = queue
        self.embedder = embedder
        self.chunking = chunking
        self.retries = retries
        self.batch_size = batch_size
        self.poll_seconds = poll_seconds

    async def embed(self, texts: list[str]) -> list[list[float]]:
        vectors: list[list[float]] = []
        for batch in batched(texts, self.batch_size, strict=False):
            vectors.extend(await self.embedder.embed(list(batch)))
        return vectors

    async def process(self, job: Job) -> None:
        try:
            chunks = await prepare(job.content, job.content_type, self.chunking)
            vectors = await self.embed([embedding_text(chunk) for chunk in chunks])
        except (NoText, UnreadableDocument) as error:
            await self.fail(job, str(error))
            return
        except ModelError as error:
            await self.retry_or_fail(job, error)
            return
        except Exception as error:
            logger.exception("document %s hit an unexpected error", job.document_id)
            await self.fail(job, f"unexpected error: {error}")
            return
        result = Result(chunks, vectors, self.embedder.model, self.chunking.method)
        if await self.queue.complete(job, result):
            logger.info("document %s ready with %d chunks", job.document_id, len(chunks))
        else:
            self.dropped(job)

    async def retry_or_fail(self, job: Job, error: ModelError) -> None:
        delay = self.retries.delay_after(job.attempts) if error.retryable else None
        if delay is None:
            await self.fail(job, str(error))
        elif await self.queue.retry(job, str(error), delay):
            logger.warning(
                "document %s attempt %d failed, retrying in %.0f s: %s",
                job.document_id,
                job.attempts,
                delay.total_seconds(),
                error,
            )
        else:
            self.dropped(job)

    async def fail(self, job: Job, error: str) -> None:
        if await self.queue.fail(job, error):
            logger.warning("document %s failed: %s", job.document_id, error)
        else:
            self.dropped(job)

    def dropped(self, job: Job) -> None:
        logger.warning(
            "document %s changed while it was processed; result dropped", job.document_id
        )

    async def run_once(self) -> bool:
        for released in await self.queue.release_expired(self.retries.max_attempts):
            logger.warning(
                "document %s: lease expired, now %s", released.document_id, released.status
            )
        job = await self.queue.claim()
        if job is None:
            return False
        await self.process(job)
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
