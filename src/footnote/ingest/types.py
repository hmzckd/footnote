from pathlib import PurePosixPath

MARKDOWN = "text/markdown"
PLAIN_TEXT = "text/plain"
PDF = "application/pdf"

TYPES_BY_EXTENSION = {
    ".md": MARKDOWN,
    ".markdown": MARKDOWN,
    ".txt": PLAIN_TEXT,
    ".pdf": PDF,
}
MAX_FILENAME = 255


class UnsupportedType(Exception):
    pass


class EmptyDocument(Exception):
    pass


def clean_filename(given: str) -> str:
    name = PurePosixPath(given.replace("\\", "/")).name.strip()
    if len(name) <= MAX_FILENAME:
        return name
    suffix = PurePosixPath(name).suffix
    return name[: MAX_FILENAME - len(suffix)] + suffix


def is_utf8_text(content: bytes) -> bool:
    if b"\x00" in content:
        return False
    try:
        content.decode("utf-8")
    except UnicodeDecodeError:
        return False
    return True


def detect_type(filename: str, content: bytes) -> str:
    if not content:
        raise EmptyDocument(filename)
    content_type = TYPES_BY_EXTENSION.get(PurePosixPath(filename).suffix.lower())
    if content_type is None:
        raise UnsupportedType("Only .md, .markdown, .txt and .pdf files are supported.")
    if content_type == PDF and not content.startswith(b"%PDF-"):
        raise UnsupportedType("The file is named .pdf but is not a PDF.")
    if content_type != PDF and not is_utf8_text(content):
        raise UnsupportedType("Text files must be UTF-8 encoded.")
    return content_type
