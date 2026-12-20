from pathlib import Path
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

Kind = Literal["concept", "identifier", "number", "unanswerable"]


def upload_name(file: str) -> str:
    return file.replace("/", "-")


class Source(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    file: str = Field(pattern=r"^[a-z0-9-]+/[^/]+\.md$")
    heading: str | None = None

    def matches(self, filename: str, heading_path: str | None) -> bool:
        if filename != upload_name(self.file):
            return False
        if self.heading is None:
            return True
        return heading_path is not None and self.heading in heading_path.split(" > ")


class Question(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str = Field(pattern=r"^[a-z0-9-]+$")
    question: str = Field(min_length=1)
    answerable: bool
    kind: Kind
    sources: list[Source]
    points: list[str]

    @model_validator(mode="after")
    def check_consistency(self) -> Self:
        if self.answerable:
            if not self.sources or not self.points:
                raise ValueError("an answerable question needs sources and points")
            if self.kind == "unanswerable":
                raise ValueError("an answerable question cannot be of kind unanswerable")
        elif self.sources or self.points or self.kind != "unanswerable":
            raise ValueError(
                "an unanswerable question has kind unanswerable, no sources and no points"
            )
        return self

    def is_relevant(self, filename: str, heading_path: str | None) -> bool:
        return any(source.matches(filename, heading_path) for source in self.sources)


def load_questions(path: Path) -> list[Question]:
    questions: list[Question] = []
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            questions.append(Question.model_validate_json(line))
        except ValidationError as error:
            raise ValueError(f"{path.name}:{number}: {error}") from None
    ids = [question.id for question in questions]
    repeated = sorted({item for item in ids if ids.count(item) > 1})
    if repeated:
        raise ValueError(f"{path.name}: repeated question ids: {', '.join(repeated)}")
    return questions


def corpus_files(corpus: Path) -> list[Path]:
    return sorted(corpus.glob("*/*.md"))


def corpus_name(path: Path) -> str:
    return upload_name(f"{path.parent.name}/{path.name}")
