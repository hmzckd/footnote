import argparse
import logging
import sys
from collections.abc import Sequence
from pathlib import Path

import uvicorn

from footnote.app import create_app
from footnote.config import Settings
from footnote.ingest.chunking import Chunk, chunk_pages
from footnote.ingest.readers import NoText, Page, UnreadableDocument, read_document
from footnote.ingest.types import EmptyDocument, UnsupportedType, detect_type

FILE_ERRORS = (EmptyDocument, UnsupportedType, UnreadableDocument, NoText, OSError)


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="footnote")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("api", help="serve the HTTP API")
    read = commands.add_parser("read", help="print the text Footnote reads from a file")
    read.add_argument("path", type=Path)
    chunk = commands.add_parser("chunk", help="print the chunks Footnote makes from a file")
    chunk.add_argument("path", type=Path)
    chunk.add_argument("--method", choices=["structured", "fixed"])
    return parser.parse_args(argv)


def serve_api(settings: Settings) -> None:
    uvicorn.run(
        create_app(settings),
        host=settings.host,
        port=settings.port,
        log_level=settings.log_level,
    )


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
    if args.command == "api":
        serve_api(settings)


if __name__ == "__main__":
    main()
