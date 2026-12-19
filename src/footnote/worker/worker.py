import asyncio
import logging
from itertools import batched

from footnote.ingest.chunking import ChunkingOptions
from footnote.ingest.prepare import embedding_text, prepare
from footnote.ingest.readers import NoText, UnreadableDocument
from footnote.models.switchyard import Embedder, ModelError
from footnote.worker.queue import DocumentQueue, Job, Result

logger = logging.getLogger(__name__)


class Worker:
    def __init__(
        self,
        queue: DocumentQueue,
        embedder: Embedder,
        chunking: ChunkingOptions,
        batch_size: int,
        poll_seconds: float,
    ) -> None:
        self.queue = queue
        self.embedder = embedder
        self.chunking = chunking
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
        except (NoText, UnreadableDocument, ModelError) as error:
            logger.warning("document %s failed: %s", job.document_id, error)
            await self.queue.fail(job, str(error))
            return
        result = Result(chunks, vectors, self.embedder.model, self.chunking.method)
        if await self.queue.complete(job, result):
            logger.info("document %s ready with %d chunks", job.document_id, len(chunks))
        else:
            logger.warning(
                "document %s changed while it was processed; result dropped", job.document_id
            )

    async def run_once(self) -> bool:
        job = await self.queue.claim()
        if job is None:
            return False
        await self.process(job)
        return True

    async def run_forever(self) -> None:
        logger.info("worker started")
        while True:
            if not await self.run_once():
                await asyncio.sleep(self.poll_seconds)
