import argparse
import logging
import sys
from collections.abc import Sequence
from pathlib import Path

import uvicorn

from footnote.app import create_app
from footnote.config import Settings
from footnote.ingest.readers import NoText, UnreadableDocument, read_document
from footnote.ingest.types import EmptyDocument, UnsupportedType, detect_type


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="footnote")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("api", help="serve the HTTP API")
    read = commands.add_parser("read", help="print the text Footnote reads from a file")
    read.add_argument("path", type=Path)
    return parser.parse_args(argv)


def serve_api(settings: Settings) -> None:
    uvicorn.run(
        create_app(settings),
        host=settings.host,
        port=settings.port,
        log_level=settings.log_level,
    )


def print_text(path: Path) -> int:
    content = path.read_bytes()
    try:
        pages = read_document(content, detect_type(path.name, content))
    except (EmptyDocument, UnsupportedType, UnreadableDocument, NoText) as error:
        print(f"{path.name}: {type(error).__name__}: {error}", file=sys.stderr)
        return 1
    for page in pages:
        label = "text" if page.number is None else f"page {page.number}"
        print(f"----- {label}: {len(page.text)} characters -----")
        print(page.text)
    return 0


def main(argv: Sequence[str] | None = None) -> None:
    args = parse_args(argv)
    if args.command == "read":
        raise SystemExit(print_text(args.path))
    settings = Settings()
    logging.basicConfig(
        level=settings.log_level.upper(),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    if args.command == "api":
        serve_api(settings)


if __name__ == "__main__":
    main()
