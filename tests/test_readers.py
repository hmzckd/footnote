import pytest

from footnote.ingest.readers import NoText, Page, UnreadableDocument, extract, read_document
from tests.support.pdf import make_pdf

MARKDOWN = "text/markdown"
PDF = "application/pdf"


def test_text_is_one_page_without_a_number() -> None:
    pages = read_document(b"# Title\n\nBody", MARKDOWN)

    assert pages == [Page(number=None, text="# Title\n\nBody")]


def test_byte_order_mark_and_windows_line_endings_are_removed() -> None:
    pages = read_document("\ufeffline one\r\nline two\r\n".encode(), "text/plain")

    assert pages[0].text == "line one\nline two\n"


def test_each_pdf_page_keeps_its_number() -> None:
    pages = read_document(make_pdf("First page text", "Second page text"), PDF)

    assert [page.number for page in pages] == [1, 2]
    assert "First page text" in pages[0].text
    assert "Second page text" in pages[1].text


def test_a_pdf_without_any_text_is_rejected() -> None:
    with pytest.raises(NoText):
        read_document(make_pdf("", ""), PDF)


def test_a_broken_pdf_is_unreadable() -> None:
    with pytest.raises(UnreadableDocument):
        read_document(b"%PDF-1.4\nthis is not a real pdf", PDF)


async def test_extract_runs_the_reader_off_the_event_loop() -> None:
    pages = await extract(make_pdf("Async page"), PDF)

    assert "Async page" in pages[0].text
