import pytest

from footnote.ingest.types import (
    EmptyDocument,
    UnsupportedType,
    clean_filename,
    detect_type,
)
from tests.support.pdf import make_pdf


@pytest.mark.parametrize(
    ("filename", "content", "expected"),
    [
        ("notes.md", b"# Notes", "text/markdown"),
        ("NOTES.MD", b"# Notes", "text/markdown"),
        ("guide.markdown", b"# Guide", "text/markdown"),
        ("plain.txt", "Türkçe metin".encode(), "text/plain"),
        ("paper.pdf", make_pdf("Hello"), "application/pdf"),
    ],
)
def test_supported_files(filename: str, content: bytes, expected: str) -> None:
    assert detect_type(filename, content) == expected


@pytest.mark.parametrize(
    ("filename", "content"),
    [
        ("report.docx", b"PK\x03\x04"),
        ("no-extension", b"text"),
        ("fake.pdf", b"just text with a pdf name"),
        ("binary.txt", b"\x00\x01\x02text"),
        ("latin1.md", "café".encode("latin-1")),
    ],
)
def test_the_name_and_the_content_must_both_fit(filename: str, content: bytes) -> None:
    with pytest.raises(UnsupportedType):
        detect_type(filename, content)


def test_an_empty_file_is_rejected() -> None:
    with pytest.raises(EmptyDocument):
        detect_type("empty.md", b"")


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        ("notes.md", "notes.md"),
        ("C:\\fakepath\\notes.md", "notes.md"),
        ("../../etc/notes.md", "notes.md"),
        ("  spaced.md  ", "spaced.md"),
    ],
)
def test_only_the_last_part_of_the_filename_is_kept(given: str, expected: str) -> None:
    assert clean_filename(given) == expected


def test_long_filenames_are_cut_but_keep_the_extension() -> None:
    cleaned = clean_filename("a" * 300 + ".pdf")

    assert len(cleaned) == 255
    assert cleaned.endswith(".pdf")
