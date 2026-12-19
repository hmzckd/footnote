import asyncio

from footnote.ingest.chunking import Chunk, ChunkingOptions, chunk_pages
from footnote.ingest.readers import NoText, read_document


def read_and_chunk(content: bytes, content_type: str, options: ChunkingOptions) -> list[Chunk]:
    chunks = chunk_pages(read_document(content, content_type), content_type, options)
    if not chunks:
        raise NoText("The document has no text to index.")
    return chunks


async def prepare(content: bytes, content_type: str, options: ChunkingOptions) -> list[Chunk]:
    return await asyncio.to_thread(read_and_chunk, content, content_type, options)


def embedding_text(chunk: Chunk) -> str:
    if chunk.heading_path:
        return f"{chunk.heading_path}\n\n{chunk.text}"
    return chunk.text
