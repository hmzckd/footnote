import math
import re
from dataclasses import dataclass, field
from typing import Literal

from footnote.ingest.readers import Page
from footnote.ingest.types import MARKDOWN

CHARACTERS_PER_TOKEN = 3
HEADING = re.compile(r"^(#{1,6})\s+(\S.*)$")
FENCES = ("```", "~~~")
SENTENCE_END = re.compile(r"(?<=[.!?])\s+")

Method = Literal["structured", "fixed"]
Kind = Literal["heading", "paragraph", "code"]


def estimate_tokens(text: str) -> int:
    return math.ceil(len(text) / CHARACTERS_PER_TOKEN)


@dataclass(frozen=True)
class ChunkingOptions:
    method: Method = "structured"
    target_tokens: int = 400
    max_tokens: int = 512
    overlap_tokens: int = 60

    def __post_init__(self) -> None:
        if not 0 < self.target_tokens <= self.max_tokens:
            raise ValueError("chunk sizes need 0 < target <= max")
        if not 0 <= self.overlap_tokens < self.target_tokens:
            raise ValueError("chunk overlap needs 0 <= overlap < target")

    @property
    def target_characters(self) -> int:
        return self.target_tokens * CHARACTERS_PER_TOKEN

    @property
    def overlap_characters(self) -> int:
        return self.overlap_tokens * CHARACTERS_PER_TOKEN


@dataclass(frozen=True)
class Chunk:
    ordinal: int
    text: str
    token_count: int
    page_from: int | None
    page_to: int | None
    heading_path: str | None


@dataclass(frozen=True)
class Block:
    kind: Kind
    text: str
    headings: tuple[str, ...]
    page: int | None


class BlockParser:
    def __init__(self, markdown: bool) -> None:
        self.markdown = markdown
        self.blocks: list[Block] = []
        self.headings: tuple[str, ...] = ()
        self.lines: list[str] = []
        self.fence: str | None = None
        self.page: int | None = None

    def flush(self, kind: Kind) -> None:
        text = "\n".join(self.lines).strip("\n")
        if text.strip():
            self.blocks.append(Block(kind, text, self.headings, self.page))
        self.lines.clear()

    def feed(self, line: str) -> None:
        stripped = line.strip()
        if self.fence is not None:
            self.lines.append(line)
            if stripped.startswith(self.fence) and len(self.lines) > 1:
                self.flush("code")
                self.fence = None
            return
        if self.markdown and stripped.startswith(FENCES):
            self.flush("paragraph")
            self.fence = stripped[:3]
            self.lines.append(line)
            return
        heading = HEADING.match(stripped) if self.markdown else None
        if heading:
            self.flush("paragraph")
            level = len(heading.group(1))
            self.headings = (*self.headings[: level - 1], heading.group(2).strip(" #"))
            self.blocks.append(Block("heading", stripped, self.headings, self.page))
            return
        if not stripped:
            self.flush("paragraph")
            return
        self.lines.append(line)

    def parse(self, pages: list[Page]) -> list[Block]:
        for page in pages:
            self.page = page.number
            for line in page.text.split("\n"):
                self.feed(line)
            self.flush("code" if self.fence is not None else "paragraph")
            self.fence = None
        return self.blocks


def split_words(text: str, limit: int) -> list[str]:
    pieces: list[str] = []
    current = ""
    for word in text.split():
        candidate = f"{current} {word}" if current else word
        if current and len(candidate) > limit:
            pieces.append(current)
            current = word
        else:
            current = candidate
    if current:
        pieces.append(current)
    return pieces


def split_sentences(text: str, limit: int) -> list[str]:
    pieces: list[str] = []
    current = ""
    for sentence in SENTENCE_END.split(text.strip()):
        if len(sentence) > limit:
            if current:
                pieces.append(current)
                current = ""
            pieces.extend(split_words(sentence, limit))
            continue
        candidate = f"{current} {sentence}" if current else sentence
        if current and len(candidate) > limit:
            pieces.append(current)
            current = sentence
        else:
            current = candidate
    if current:
        pieces.append(current)
    return pieces


def split_lines(text: str, limit: int) -> list[str]:
    pieces: list[str] = []
    current = ""
    for line in text.split("\n"):
        if len(line) > limit:
            if current:
                pieces.append(current)
                current = ""
            pieces.extend(split_sentences(line, limit))
            continue
        candidate = f"{current}\n{line}" if current else line
        if current and len(candidate) > limit:
            pieces.append(current)
            current = line
        else:
            current = candidate
    if current:
        pieces.append(current)
    return pieces


def tail_lines(text: str, limit: int) -> str:
    kept: list[str] = []
    for line in reversed(text.split("\n")):
        if len("\n".join([line, *kept])) > limit:
            break
        kept.insert(0, line)
    return "\n".join(kept)


def tail(text: str, limit: int) -> str:
    if limit == 0:
        return ""
    if "\n" in text.strip():
        return tail_lines(text.strip(), limit)
    taken = ""
    for sentence in reversed(SENTENCE_END.split(text.strip())):
        candidate = f"{sentence} {taken}" if taken else sentence
        if len(candidate) > limit:
            break
        taken = candidate
    if taken:
        return taken
    words = text.split()
    kept: list[str] = []
    while words and len(" ".join([words[-1], *kept])) <= limit:
        kept.insert(0, words.pop())
    return " ".join(kept)


@dataclass
class Draft:
    units: list[Block] = field(default_factory=list)

    def text(self, extra: Block | None = None) -> str:
        units = [*self.units, extra] if extra else self.units
        return "\n\n".join(unit.text for unit in units)

    def has_body(self) -> bool:
        return any(unit.kind != "heading" for unit in self.units)


class StructuredChunker:
    def __init__(self, options: ChunkingOptions) -> None:
        self.options = options
        self.chunks: list[Chunk] = []
        self.draft = Draft()

    def emit(self) -> None:
        if self.draft.has_body():
            units = self.draft.units
            text = self.draft.text()
            pages = [unit.page for unit in units if unit.page is not None]
            headings = units[-1].headings
            self.chunks.append(
                Chunk(
                    ordinal=len(self.chunks),
                    text=text,
                    token_count=estimate_tokens(text),
                    page_from=min(pages) if pages else None,
                    page_to=max(pages) if pages else None,
                    heading_path=" > ".join(headings) or None,
                )
            )
        self.draft = Draft()

    def overlap_for(self, last: Block, piece: Block) -> Block | None:
        if last.kind != "paragraph":
            return None
        text = tail(last.text, self.options.overlap_characters)
        if not text:
            return None
        overlap = Block("paragraph", text, last.headings, last.page)
        if estimate_tokens(Draft([overlap, piece]).text()) > self.options.max_tokens:
            return None
        return overlap

    def add_heading(self, block: Block) -> None:
        if self.draft.has_body():
            self.emit()
        self.draft.units.append(block)

    def add_body(self, piece: Block) -> None:
        too_big = estimate_tokens(self.draft.text(piece)) > self.options.target_tokens
        if self.draft.has_body() and too_big:
            last = self.draft.units[-1]
            self.emit()
            overlap = self.overlap_for(last, piece)
            if overlap is not None:
                self.draft.units.append(overlap)
        self.draft.units.append(piece)

    def pieces(self, block: Block) -> list[Block]:
        if block.kind != "paragraph" or len(block.text) <= self.options.target_characters:
            return [block]
        return [
            Block("paragraph", text, block.headings, block.page)
            for text in split_lines(block.text, self.options.target_characters)
        ]

    def run(self, blocks: list[Block]) -> list[Chunk]:
        for block in blocks:
            if block.kind == "heading":
                self.add_heading(block)
                continue
            for piece in self.pieces(block):
                self.add_body(piece)
        self.emit()
        return self.chunks


def fixed_chunks(pages: list[Page], options: ChunkingOptions) -> list[Chunk]:
    text = ""
    starts: list[tuple[int, int | None]] = []
    for page in pages:
        if text:
            text += "\n\n"
        starts.append((len(text), page.number))
        text += page.text

    def pages_between(begin: int, end: int) -> list[int]:
        return [
            number
            for index, (start, number) in enumerate(starts)
            if number is not None
            and start < end
            and (index + 1 == len(starts) or starts[index + 1][0] > begin)
        ]

    size = options.target_characters
    step = size - options.overlap_characters
    chunks: list[Chunk] = []
    begin = 0
    while begin < len(text):
        window = text[begin : begin + size]
        if window.strip():
            numbers = pages_between(begin, begin + len(window))
            chunks.append(
                Chunk(
                    ordinal=len(chunks),
                    text=window,
                    token_count=estimate_tokens(window),
                    page_from=min(numbers) if numbers else None,
                    page_to=max(numbers) if numbers else None,
                    heading_path=None,
                )
            )
        if begin + size >= len(text):
            break
        begin += step
    return chunks


def chunk_pages(pages: list[Page], content_type: str, options: ChunkingOptions) -> list[Chunk]:
    if options.method == "fixed":
        return fixed_chunks(pages, options)
    blocks = BlockParser(markdown=content_type == MARKDOWN).parse(pages)
    return StructuredChunker(options).run(blocks)
