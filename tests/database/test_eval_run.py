import json
from pathlib import Path

import pytest
from httpx2 import AsyncClient

from footnote.eval.client import FootnoteApi
from footnote.eval.judge import Judge
from footnote.eval.questions import Question
from footnote.eval.report import answer_report, search_report, write_report
from footnote.eval.runner import (
    VARIANTS,
    EvalError,
    Wait,
    load_corpus,
    run_answers,
    run_search,
)
from footnote.retrieval.search import Threshold
from footnote.worker.worker import Worker
from tests.database.conftest import new_collection
from tests.support.fake_openai import FakeOpenAI
from tests.test_judge import StubChat

LOCK_ADR = (
    b"# Lock the product row\n\nOrders are locked with FOR UPDATE so two buyers cannot take "
    b"the last item.\n"
)
SHOP_README = (
    b"# Shop\n\n## Retries\n\nFailed payments are retried three times with a growing pause.\n\n"
    b"## Deploy\n\nThe service ships as one Docker image and starts with docker compose.\n"
)
BANK_GLOSSARY = b"# Bank\n\n## Ledger\n\nA ledger entry moves money between two accounts.\n"


def question(id: str, text: str, file: str | None, heading: str | None = None) -> Question:
    sources = [{"file": file, "heading": heading}] if file else []
    return Question.model_validate(
        {
            "id": id,
            "question": text,
            "answerable": file is not None,
            "kind": "concept" if file else "unanswerable",
            "sources": sources,
            "points": ["A point"] if file else [],
        }
    )


QUESTIONS = [
    question(
        "shop-01",
        "How are orders locked with FOR UPDATE so two buyers cannot take the last item?",
        "shop/0001-lock-the-product-row.md",
    ),
    question(
        "shop-02",
        "How many times are failed payments retried and with what pause?",
        "shop/README.md",
        "Retries",
    ),
    question("none-01", "Which colour does the sky turn at sunset over the sea?", None),
]


@pytest.fixture
def corpus(tmp_path: Path) -> Path:
    root = tmp_path / "corpus"
    for name, content in (
        ("shop/0001-lock-the-product-row.md", LOCK_ADR),
        ("shop/README.md", SHOP_README),
        ("bank/GLOSSARY.md", BANK_GLOSSARY),
    ):
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
    return root


@pytest.fixture
async def eval_api(api: AsyncClient) -> FootnoteApi:
    return FootnoteApi(api, await new_collection(api, "eval"))


def drain(worker: Worker) -> Wait:
    async def wait() -> None:
        while await worker.run_once():
            pass

    return wait


async def loaded(eval_api: FootnoteApi, corpus: Path, worker: Worker) -> FootnoteApi:
    await load_corpus(eval_api, corpus, drain(worker), 30, lambda _: None)
    return eval_api


async def test_the_corpus_is_uploaded_under_repository_names_and_waited_for(
    eval_api: FootnoteApi, corpus: Path, worker: Worker
) -> None:
    lines: list[str] = []

    count = await load_corpus(eval_api, corpus, drain(worker), 30, lines.append)
    again = await load_corpus(eval_api, corpus, drain(worker), 30, lines.append)

    documents = await eval_api.documents()
    assert (count, again) == (3, 3)
    assert sorted(document.filename for document in documents) == [
        "bank-GLOSSARY.md",
        "shop-0001-lock-the-product-row.md",
        "shop-README.md",
    ]
    assert {document.status for document in documents} == {"ready"}
    assert "3 of 3 documents ready" in lines


async def test_a_failed_document_stops_the_run(
    eval_api: FootnoteApi, corpus: Path, worker: Worker, fake: FakeOpenAI
) -> None:
    fake.failures.extend([400, 400, 400])

    with pytest.raises(EvalError, match="documents failed"):
        await load_corpus(eval_api, corpus, drain(worker), 30, lambda _: None)


async def test_a_corpus_that_is_never_ready_times_out(eval_api: FootnoteApi, corpus: Path) -> None:
    async def idle() -> None:
        return None

    with pytest.raises(EvalError, match="3 documents not ready"):
        await load_corpus(eval_api, corpus, idle, 0, lambda _: None)


async def test_each_variant_finds_the_source_and_only_one_reranks(
    eval_api: FootnoteApi, corpus: Path, worker: Worker
) -> None:
    api = await loaded(eval_api, corpus, worker)

    records = await run_search(api, QUESTIONS, list(VARIANTS.values()), 10, 5, lambda _: None)

    assert set(records) == {"vector", "text", "hybrid", "hybrid+rerank"}
    for name, items in records.items():
        assert [item.question_id for item in items] == ["shop-01", "shop-02", "none-01"]
        assert items[0].rank == 1, name
        assert all(item.reranked is (name == "hybrid+rerank") for item in items)
    assert records["text"][0].min_vector_distance is None
    assert records["vector"][0].min_vector_distance is not None
    reranked = records["hybrid+rerank"]
    assert reranked[0].best_rerank_score is not None
    assert reranked[2].rank is None


async def test_the_search_report_has_metrics_sweeps_and_files(
    eval_api: FootnoteApi, corpus: Path, worker: Worker, tmp_path: Path
) -> None:
    api = await loaded(eval_api, corpus, worker)
    records = await run_search(api, QUESTIONS, list(VARIANTS.values()), 10, 5, lambda _: None)

    report = search_report(records, Threshold(), {"label": "test"})
    paths = write_report(report, tmp_path / "results", "2026-12-20-test-search")

    summary = report.data["summary"]["hybrid+rerank"]
    assert summary["recall_at_5"] == 1.0
    assert summary["refusals"]["unanswerable"] == 1
    assert set(report.data["sweeps"]) == {"rerank_score", "vector_distance"}
    assert set(report.data["best"]) == {"rerank_score", "vector_distance"}
    assert "Best limit on this set: **" in report.markdown
    assert "| hybrid+rerank | 100% |" in report.markdown
    assert [path.name for path in paths] == [
        "2026-12-20-test-search.json",
        "2026-12-20-test-search.md",
    ]
    assert json.loads(paths[0].read_text())["meta"] == {"label": "test"}


async def test_an_answer_run_records_refusals_citations_and_the_judge(
    eval_api: FootnoteApi, corpus: Path, worker: Worker, fake: FakeOpenAI
) -> None:
    api = await loaded(eval_api, corpus, worker)
    judge = StubChat('{"points": [true], "unsupported_claims": []}')

    records = await run_answers(api, QUESTIONS, Judge(judge), lambda _: None)

    locked, retries, sky = records
    assert (locked.answered, locked.grounded, locked.points) == (True, True, [True])
    assert retries.answered is True
    assert (sky.answered, sky.points, sky.judge_error) == (False, None, None)
    assert len(judge.calls) == 2
    assert len(fake.chat_requests) == 2
    report = answer_report(records, {"label": "test"})
    summary = report.data["summary"]
    assert (summary["right_refusals"], summary["wrong_refusals"]) == (1, 0)
    assert (summary["correctness"], summary["faithfulness"], summary["grounded"]) == (1, 1, 1)


async def test_a_judge_reply_that_does_not_fit_is_recorded_not_raised(
    eval_api: FootnoteApi, corpus: Path, worker: Worker
) -> None:
    api = await loaded(eval_api, corpus, worker)

    records = await run_answers(api, QUESTIONS[:1], Judge(StubChat("fine")), lambda _: None)

    assert records[0].points is None
    assert records[0].judge_error == "the judge sent no JSON object"
    summary = answer_report(records, {"label": "test"}).data["summary"]
    assert (summary["judged"], summary["judge_errors"], summary["correctness"]) == (0, 1, None)


async def test_without_a_judge_nothing_is_graded(
    eval_api: FootnoteApi, corpus: Path, worker: Worker
) -> None:
    api = await loaded(eval_api, corpus, worker)

    records = await run_answers(api, QUESTIONS, None, lambda _: None)

    assert all(record.points is None and record.judge_error is None for record in records)
    assert (
        "| Correctness (share of points) | - |" in answer_report(records, {"label": "t"}).markdown
    )
