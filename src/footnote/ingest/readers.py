import asyncio
import io
from dataclasses import dataclass

from pypdf import PdfReader
from pypdf.errors import PyPdfError

from footnote.ingest.types import PDF


@dataclass(frozen=True)
class Page:
    number: int | None
    text: str


class UnreadableDocument(Exception):
    pass


class NoText(Exception):
    pass


def normalize(text: str) -> str:
    return text.removeprefix("\ufeff").replace("\r\n", "\n").replace("\r", "\n")


def read_text(content: bytes) -> list[Page]:
    try:
        return [Page(number=None, text=normalize(content.decode("utf-8")))]
    except UnicodeDecodeError as error:
        raise UnreadableDocument("The text is not valid UTF-8.") from error


def read_pdf(content: bytes) -> list[Page]:
    try:
        reader = PdfReader(io.BytesIO(content))
        if reader.is_encrypted:
            raise UnreadableDocument("The PDF is password protected.")
        pages = [
            Page(number=number, text=normalize(page.extract_text() or ""))
            for number, page in enumerate(reader.pages, start=1)
        ]
    except PyPdfError as error:
        raise UnreadableDocument(f"The PDF cannot be read: {error}") from error
    if not any(page.text.strip() for page in pages):
        raise NoText("The PDF has no text layer; scanned pages are not supported.")
    return pages


def read_document(content: bytes, content_type: str) -> list[Page]:
    if content_type == PDF:
        return read_pdf(content)
    return read_text(content)


async def extract(content: bytes, content_type: str) -> list[Page]:
    return await asyncio.to_thread(read_document, content, content_type)
