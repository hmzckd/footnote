import json
from pathlib import Path

import pytest

from footnote.config import Settings
from footnote.eval.questions import (
    Question,
    Source,
    corpus_files,
    load_questions,
    upload_name,
)
from footnote.ingest.chunking import chunk_pages
from footnote.ingest.readers import read_document
from footnote.ingest.types import detect_type

ROOT = Path(__file__).resolve().parents[1]
CORPUS = ROOT / "eval" / "corpus"
QUESTIONS = ROOT / "eval" / "questions.jsonl"


def heading_segments(path: Path) -> set[str]:
    content = path.read_bytes()
    content_type = detect_type(path.name, content)
    chunks = chunk_pages(read_document(content, content_type), content_type, Settings().chunking())
    return {
        segment
        for chunk in chunks
        if chunk.heading_path
        for segment in chunk.heading_path.split(" > ")
    }


def test_the_question_set_has_41_answerable_and_5_unanswerable_questions() -> None:
    questions = load_questions(QUESTIONS)

    assert len(questions) == 46
    assert sum(not question.answerable for question in questions) == 5
    assert len({question.id for question in questions}) == 46


def test_every_source_is_a_file_of_the_corpus() -> None:
    files = {f"{path.parent.name}/{path.name}" for path in corpus_files(CORPUS)}

    for question in load_questions(QUESTIONS):
        for source in question.sources:
            assert source.file in files, f"{question.id}: {source.file}"


def test_every_heading_is_a_heading_the_chunker_finds() -> None:
    for question in load_questions(QUESTIONS):
        for source in question.sources:
            if source.heading is not None:
                segments = heading_segments(CORPUS / source.file)
                assert source.heading in segments, f"{question.id}: {source.heading}"


def test_every_repository_has_questions() -> None:
    repositories = {path.parent.name for path in corpus_files(CORPUS)}
    asked = {
        source.file.split("/")[0]
        for question in load_questions(QUESTIONS)
        for source in question.sources
    }

    assert asked == repositories


def test_the_upload_name_keeps_the_repository() -> None:
    assert upload_name("flashcart/README.md") == "flashcart-README.md"


@pytest.mark.parametrize(
    ("source", "filename", "heading_path", "expected"),
    [
        (Source(file="a/0001-x.md"), "a-0001-x.md", "X > Context", True),
        (Source(file="a/0001-x.md"), "b-0001-x.md", "X > Context", False),
        (Source(file="a/README.md", heading="Tracing"), "a-README.md", "A > Tracing", True),
        (Source(file="a/README.md", heading="Tracing"), "a-README.md", "A > Stack", False),
        (Source(file="a/README.md", heading="Trac"), "a-README.md", "A > Tracing", False),
        (Source(file="a/README.md", heading="Tracing"), "a-README.md", None, False),
    ],
)
def test_a_source_matches_its_file_and_heading(
    source: Source, filename: str, heading_path: str | None, expected: bool
) -> None:
    assert source.matches(filename, heading_path) is expected


def write_lines(path: Path, *items: dict[str, object]) -> Path:
    path.write_text("".join(json.dumps(item) + "\n" for item in items))
    return path


ANSWERABLE: dict[str, object] = {
    "id": "a-01",
    "question": "Why?",
    "answerable": True,
    "kind": "concept",
    "sources": [{"file": "a/README.md", "heading": None}],
    "points": ["Because"],
}


@pytest.mark.parametrize(
    "change",
    [
        {"sources": []},
        {"points": []},
        {"answerable": False},
        {"kind": "unanswerable"},
        {"id": "A 01"},
        {"extra": 1},
    ],
)
def test_an_inconsistent_question_names_its_line(tmp_path: Path, change: dict[str, object]) -> None:
    path = write_lines(tmp_path / "questions.jsonl", ANSWERABLE, {**ANSWERABLE, **change})

    with pytest.raises(ValueError, match=r"questions\.jsonl:2"):
        load_questions(path)


def test_a_repeated_id_is_refused(tmp_path: Path) -> None:
    path = write_lines(tmp_path / "questions.jsonl", ANSWERABLE, ANSWERABLE)

    with pytest.raises(ValueError, match="a-01"):
        load_questions(path)


def test_a_question_finds_its_relevant_chunks() -> None:
    question = Question.model_validate(ANSWERABLE)

    assert question.is_relevant("a-README.md", "A > Anything")
    assert not question.is_relevant("b-README.md", "A > Anything")
