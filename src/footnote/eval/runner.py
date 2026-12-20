import time
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

from footnote.answer.prompt import NOT_FOUND
from footnote.eval.client import FootnoteApi, SearchReply
from footnote.eval.judge import Judge, JudgeFailed
from footnote.eval.metrics import SearchRecord, first_relevant_rank
from footnote.eval.questions import Question, corpus_files, corpus_name
from footnote.models.switchyard import ModelError
from footnote.retrieval.search import SearchMode

Log = Callable[[str], None]
Wait = Callable[[], Awaitable[None]]


class EvalError(Exception):
    pass


@dataclass(frozen=True)
class Variant:
    name: str
    mode: SearchMode
    rerank: bool


VARIANTS = {
    variant.name: variant
    for variant in (
        Variant("vector", "vector", rerank=False),
        Variant("text", "text", rerank=False),
        Variant("hybrid", "hybrid", rerank=False),
        Variant("hybrid+rerank", "hybrid", rerank=True),
    )
}


@dataclass(frozen=True)
class AnswerRecord:
    question_id: str
    kind: str
    answerable: bool
    search_answerable: bool
    answered: bool
    grounded: bool
    citations: int
    dropped_citations: int
    reranked: bool
    chat_model: str | None
    answer: str
    timings_ms: dict[str, float | None]
    points: list[bool] | None
    unsupported: list[str] | None
    judge_error: str | None


async def load_corpus(
    api: FootnoteApi, corpus: Path, wait: Wait, timeout_seconds: float, log: Log
) -> int:
    files = corpus_files(corpus)
    if not files:
        raise EvalError(f"no .md files under {corpus}")
    ids = set()
    for path in files:
        state = await api.upload(corpus_name(path), path.read_bytes())
        ids.add(state.id)
    log(f"uploaded {len(files)} files")
    deadline = time.monotonic() + timeout_seconds
    ready = -1
    while True:
        states = [state for state in await api.documents() if state.id in ids]
        failed = [state for state in states if state.status == "failed"]
        if failed:
            names = ", ".join(f"{state.filename} ({state.error})" for state in failed)
            raise EvalError(f"documents failed: {names}")
        done = sum(1 for state in states if state.status == "ready")
        if done != ready:
            ready = done
            log(f"{ready} of {len(ids)} documents ready")
        if ready == len(ids):
            return len(files)
        if time.monotonic() > deadline:
            raise EvalError(f"{len(ids) - ready} documents not ready after {timeout_seconds:g} s")
        await wait()


def search_record(question: Question, reply: SearchReply, decision_hits: int) -> SearchRecord:
    deciding = reply.results[:decision_hits]
    distances = [hit.vector_distance for hit in deciding if hit.vector_distance is not None]
    best = deciding[0].rerank_score if reply.reranked and deciding else None
    return SearchRecord(
        question_id=question.id,
        kind=question.kind,
        answerable=question.answerable,
        rank=first_relevant_rank(question, reply.results),
        reranked=reply.reranked,
        best_rerank_score=best,
        min_vector_distance=min(distances) if distances else None,
        timings_ms=reply.timings_ms,
    )


async def run_search(
    api: FootnoteApi,
    questions: Sequence[Question],
    variants: Sequence[Variant],
    top_k: int,
    decision_hits: int,
    log: Log,
) -> dict[str, list[SearchRecord]]:
    records: dict[str, list[SearchRecord]] = {variant.name: [] for variant in variants}
    for number, question in enumerate(questions, start=1):
        ranks = []
        for variant in variants:
            reply = await api.search(question.question, top_k, variant.mode, variant.rerank)
            record = search_record(question, reply, decision_hits)
            records[variant.name].append(record)
            ranks.append(f"{variant.name} {record.rank or '-'}")
        log(f"[{number}/{len(questions)}] {question.id}: {', '.join(ranks)}")
    return records


async def run_answers(
    api: FootnoteApi, questions: Sequence[Question], judge: Judge | None, log: Log
) -> list[AnswerRecord]:
    records = []
    for number, question in enumerate(questions, start=1):
        reply = await api.query(question.question)
        answered = reply.answerable and reply.answer.strip() != NOT_FOUND
        points = unsupported = judge_error = None
        if judge is not None and answered:
            sources = [source.text for source in reply.sources]
            try:
                verdict = await judge.grade(question, reply.answer, sources)
            except (JudgeFailed, ModelError) as error:
                judge_error = str(error)
            else:
                points, unsupported = verdict.points, verdict.unsupported
        records.append(
            AnswerRecord(
                question_id=question.id,
                kind=question.kind,
                answerable=question.answerable,
                search_answerable=reply.answerable,
                answered=answered,
                grounded=reply.grounded,
                citations=len(reply.citations),
                dropped_citations=reply.dropped_citations,
                reranked=reply.reranked,
                chat_model=reply.chat_model,
                answer=reply.answer,
                timings_ms=reply.timings_ms,
                points=points,
                unsupported=unsupported,
                judge_error=judge_error,
            )
        )
        state = "answered" if answered else "refused"
        log(f"[{number}/{len(questions)}] {question.id}: {state}")
    return records
