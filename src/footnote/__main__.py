import argparse
import asyncio
import logging
import os
import sys
from collections.abc import Sequence
from datetime import timedelta
from pathlib import Path

import httpx2
import uvicorn
from sqlalchemy.ext.asyncio import AsyncEngine

from footnote.app import create_app
from footnote.bootstrap import BootstrapError, ensure_key
from footnote.clock import SystemClock
from footnote.config import KeyFileMissing, Settings
from footnote.db.session import create_engine, session_factory
from footnote.ingest.chunking import Chunk, chunk_pages
from footnote.ingest.readers import NoText, Page, UnreadableDocument, read_document
from footnote.ingest.types import EmptyDocument, UnsupportedType, detect_type
from footnote.metrics import WorkerMetrics, serve_metrics
from footnote.models.switchyard import SwitchyardClient
from footnote.worker.queue import DocumentQueue
from footnote.worker.worker import Worker

FILE_ERRORS = (EmptyDocument, UnsupportedType, UnreadableDocument, NoText, OSError)


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="footnote")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("api", help="serve the HTTP API")
    commands.add_parser("worker", help="process queued documents")
    reindex = commands.add_parser("reindex", help="queue documents to be processed again")
    reindex.add_argument(
        "--failed", action="store_true", help="queue only the documents that failed"
    )
    read = commands.add_parser("read", help="print the text Footnote reads from a file")
    read.add_argument("path", type=Path)
    chunk = commands.add_parser("chunk", help="print the chunks Footnote makes from a file")
    chunk.add_argument("path", type=Path)
    chunk.add_argument("--method", choices=["structured", "fixed"])
    commands.add_parser(
        "switchyard-key",
        help="make sure FOOTNOTE_SWITCHYARD_KEY_FILE holds a working Switchyard key",
    )
    return parser.parse_args(argv)


def serve_api(settings: Settings) -> None:
    uvicorn.run(
        create_app(settings),
        host=settings.host,
        port=settings.port,
        log_level=settings.log_level,
    )


async def run_worker(settings: Settings) -> None:
    try:
        key = settings.switchyard_api_key()
    except KeyFileMissing as error:
        raise SystemExit(str(error)) from None
    if not key:
        raise SystemExit(
            "Set FOOTNOTE_SWITCHYARD_KEY (or FOOTNOTE_SWITCHYARD_KEY_FILE) to a Switchyard key "
            "that may use the embed alias."
        )
    engine = create_engine(settings.database_url)
    embedder = SwitchyardClient(
        base_url=settings.switchyard_url,
        api_key=key,
        embedding_model=settings.embedding_model,
        timeout_seconds=settings.model_timeout_seconds,
    )
    metrics = WorkerMetrics()
    if settings.worker_metrics_port:
        serve_metrics(metrics.registry, settings.host, settings.worker_metrics_port)
        logging.getLogger(__name__).info(
            "worker metrics on http://%s:%d/metrics", settings.host, settings.worker_metrics_port
        )
    worker = Worker(
        document_queue(engine, settings),
        embedder,
        settings.chunking(),
        settings.retries(),
        batch_size=settings.embedding_batch_size,
        poll_seconds=settings.worker_poll_seconds,
        metrics=metrics,
    )
    try:
        await worker.run_forever()
    finally:
        await embedder.close()
        await engine.dispose()


def document_queue(engine: AsyncEngine, settings: Settings) -> DocumentQueue:
    lease = timedelta(seconds=settings.worker_lease_seconds)
    return DocumentQueue(session_factory(engine), lease, SystemClock())


async def reindex(settings: Settings, only_failed: bool) -> int:
    engine = create_engine(settings.database_url)
    try:
        statuses = ["failed"] if only_failed else ["ready", "failed"]
        return await document_queue(engine, settings).requeue(statuses)
    finally:
        await engine.dispose()


def switchyard_key(settings: Settings) -> None:
    admin_key = os.environ.get("SWITCHYARD_ADMIN_KEY", "")
    try:
        outcome = ensure_key(settings, admin_key)
    except (BootstrapError, httpx2.HTTPError) as error:
        raise SystemExit(f"switchyard-key failed: {error}") from None
    print(f"Switchyard key {outcome}: {settings.switchyard_key_file}")


def load_pages(path: Path) -> tuple[list[Page], str]:
    content = path.read_bytes()
    content_type = detect_type(path.name, content)
    return read_document(content, content_type), content_type


def print_text(path: Path) -> None:
    pages, _ = load_pages(path)
    for page in pages:
        label = "text" if page.number is None else f"page {page.number}"
        print(f"----- {label}: {len(page.text)} characters -----")
        print(page.text)


def page_label(chunk: Chunk) -> str | None:
    if chunk.page_from is None:
        return None
    if chunk.page_from == chunk.page_to:
        return f"page {chunk.page_from}"
    return f"pages {chunk.page_from}-{chunk.page_to}"


def describe(chunk: Chunk) -> str:
    parts = [f"chunk {chunk.ordinal}", f"~{chunk.token_count} tokens"]
    parts += [part for part in (page_label(chunk), chunk.heading_path) if part]
    return " | ".join(parts)


def print_chunks(path: Path, settings: Settings, method: str | None) -> None:
    pages, content_type = load_pages(path)
    options = settings.model_copy(update={"chunker": method or settings.chunker}).chunking()
    chunks = chunk_pages(pages, content_type, options)
    for chunk in chunks:
        print(f"----- {describe(chunk)} -----")
        print(chunk.text)
    total = sum(chunk.token_count for chunk in chunks)
    average = total // len(chunks) if chunks else 0
    print(f"===== {len(chunks)} chunks ({options.method}), ~{average} tokens on average =====")


def run_file_command(args: argparse.Namespace, settings: Settings) -> int:
    try:
        if args.command == "read":
            print_text(args.path)
        else:
            print_chunks(args.path, settings, args.method)
    except FILE_ERRORS as error:
        print(f"{args.path.name}: {type(error).__name__}: {error}", file=sys.stderr)
        return 1
    return 0


def main(argv: Sequence[str] | None = None) -> None:
    args = parse_args(argv)
    settings = Settings()
    if args.command in ("read", "chunk"):
        raise SystemExit(run_file_command(args, settings))
    logging.basicConfig(
        level=settings.log_level.upper(),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    logging.getLogger("httpx2").setLevel(logging.WARNING)
    if args.command == "api":
        serve_api(settings)
    elif args.command == "worker":
        try:
            asyncio.run(run_worker(settings))
        except KeyboardInterrupt:
            logging.getLogger(__name__).info("worker stopped")
    elif args.command == "reindex":
        count = asyncio.run(reindex(settings, args.failed))
        print(f"queued {count} documents")
    elif args.command == "switchyard-key":
        switchyard_key(settings)


if __name__ == "__main__":
    main()
