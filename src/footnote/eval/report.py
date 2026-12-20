import json
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from footnote.eval.metrics import (
    SearchRecord,
    SweepRow,
    best_row,
    mrr_at,
    percentile,
    recall_at,
    refusals,
    sweep_distance,
    sweep_rerank,
)
from footnote.eval.runner import AnswerRecord
from footnote.retrieval.search import Threshold

KINDS = ("concept", "identifier", "number")
RERANK_LIMITS = (0.05, 0.1, 0.15, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7)
DISTANCE_LIMITS = (0.3, 0.35, 0.4, 0.45, 0.5, 0.55, 0.6, 0.65, 0.7)


@dataclass(frozen=True)
class Report:
    data: dict[str, Any]
    markdown: str


def share(value: float) -> str:
    return f"{value:.0%}"


def ms(value: float | None) -> str:
    return "-" if value is None else f"{value:,.0f}"


def table(header: Sequence[str], rows: Sequence[Sequence[object]]) -> list[str]:
    lines = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    lines += ["| " + " | ".join(str(cell) for cell in row) + " |" for row in rows]
    return lines


def latency(values: Sequence[float]) -> dict[str, float | None]:
    return {"p50": percentile(values, 50), "p95": percentile(values, 95)}


def variant_summary(records: Sequence[SearchRecord], threshold: Threshold) -> dict[str, Any]:
    refused = refusals(records, threshold)
    totals = [sum(record.timings_ms.values()) for record in records]
    by_kind = {
        kind: recall_at([record for record in records if record.kind == kind], 5) for kind in KINDS
    }
    return {
        "recall_at_1": recall_at(records, 1),
        "recall_at_5": recall_at(records, 5),
        "recall_at_10": recall_at(records, 10),
        "mrr_at_10": mrr_at(records, 10),
        "recall_at_5_by_kind": by_kind,
        "reranked": sum(record.reranked for record in records),
        "refusals": asdict(refused) | {"accuracy": refused.accuracy},
        "latency_ms": latency(totals),
    }


def sweep_lines(title: str, rows: Sequence[SweepRow], current: float) -> list[str]:
    body = [
        (
            f"**{row.limit:g}**" if row.limit == current else f"{row.limit:g}",
            f"{row.correct} of {row.unanswerable}",
            f"{row.wrong} of {row.answerable}",
            share(row.accuracy),
        )
        for row in rows
    ]
    header = ("Limit", "Right refusals", "Wrong refusals", "Accuracy")
    lines = ["", f"### {title}", "", *table(header, body)]
    best = best_row(rows)
    if best is not None:
        lines += [
            "",
            f"Best limit on this set: **{best.limit:g}** "
            f"({share(best.accuracy)} of decisions right, "
            f"{best.correct} of {best.unanswerable} right refusals, "
            f"{best.wrong} of {best.answerable} wrong refusals).",
        ]
    return lines


def best_limits(sweeps: dict[str, list[SweepRow]]) -> dict[str, float]:
    limits: dict[str, float] = {}
    for name, rows in sweeps.items():
        best = best_row(rows)
        if best is not None:
            limits[name] = best.limit
    return limits


def search_report(
    records: dict[str, list[SearchRecord]], threshold: Threshold, meta: dict[str, Any]
) -> Report:
    summary = {name: variant_summary(items, threshold) for name, items in records.items()}
    sweeps: dict[str, list[SweepRow]] = {}
    lines = [f"# Retrieval evaluation: {meta['label']}", "", *meta_lines(meta), ""]
    lines += ["## Variants", ""]
    rows = [
        (
            name,
            share(item["recall_at_1"]),
            share(item["recall_at_5"]),
            share(item["recall_at_10"]),
            f"{item['mrr_at_10']:.2f}",
            f"{item['refusals']['correct']} of {item['refusals']['unanswerable']}",
            f"{item['refusals']['wrong']} of {item['refusals']['answerable']}",
            ms(item["latency_ms"]["p50"]),
            ms(item["latency_ms"]["p95"]),
        )
        for name, item in summary.items()
    ]
    header = (
        "Variant",
        "Recall@1",
        "Recall@5",
        "Recall@10",
        "MRR@10",
        "Right refusals",
        "Wrong refusals",
        "p50 ms",
        "p95 ms",
    )
    lines += table(header, rows)
    lines += ["", "## Recall@5 by kind of question", ""]
    kind_rows = [
        (name, *(share(item["recall_at_5_by_kind"][kind]) for kind in KINDS))
        for name, item in summary.items()
    ]
    lines += table(("Variant", *KINDS), kind_rows)
    lines += ["", "## Thresholds"]
    reranked = records.get("hybrid+rerank", [])
    if any(record.reranked for record in reranked):
        sweeps["rerank_score"] = sweep_rerank(reranked, RERANK_LIMITS)
        lines += sweep_lines(
            "Best rerank score (hybrid+rerank)",
            sweeps["rerank_score"],
            threshold.min_rerank_score,
        )
    fused = records.get("hybrid") or records.get("vector") or []
    if any(record.min_vector_distance is not None for record in fused):
        sweeps["vector_distance"] = sweep_distance(fused, DISTANCE_LIMITS)
        lines += sweep_lines(
            "Closest vector distance (without the reranker)",
            sweeps["vector_distance"],
            threshold.max_vector_distance,
        )
    lines += ["", "## Questions", ""]
    lines += question_lines(records)
    data = {
        "meta": meta,
        "threshold": asdict(threshold),
        "summary": summary,
        "sweeps": {name: [asdict(row) for row in rows] for name, rows in sweeps.items()},
        "best": best_limits(sweeps),
        "records": {name: [asdict(record) for record in items] for name, items in records.items()},
    }
    return Report(data, "\n".join(lines) + "\n")


def question_lines(records: dict[str, list[SearchRecord]]) -> list[str]:
    names = list(records)
    first = records[names[0]]
    rows = []
    for index, record in enumerate(first):
        ranks = [records[name][index].rank for name in names]
        best = records.get("hybrid+rerank", first)[index]
        rows.append(
            (
                record.question_id,
                record.kind,
                *(rank or "-" for rank in ranks),
                "-" if best.best_rerank_score is None else f"{best.best_rerank_score:.3f}",
                "-" if best.min_vector_distance is None else f"{best.min_vector_distance:.3f}",
            )
        )
    header = ("Question", "Kind", *(f"Rank {name}" for name in names), "Rerank", "Distance")
    return table(header, rows)


META_NAMES = {"url": "Footnote URL", "chat_model": "Answer model", "corpus_files": "Corpus files"}


def meta_lines(meta: dict[str, Any]) -> list[str]:
    return [f"- {META_NAMES.get(name, name.capitalize())}: {value}" for name, value in meta.items()]


def answer_summary(records: Sequence[AnswerRecord]) -> dict[str, Any]:
    answerable = [record for record in records if record.answerable]
    unanswerable = [record for record in records if not record.answerable]
    answered = [record for record in records if record.answered]
    judged = [record for record in records if record.points is not None]
    graded = [record for record in answerable if not record.answered or record.points is not None]
    correctness = [
        sum(record.points) / len(record.points) if record.answered and record.points else 0.0
        for record in graded
    ]
    faithful = [record for record in judged if not record.unsupported]
    totals = [record.timings_ms.get("total") or 0.0 for record in answered]
    return {
        "questions": len(records),
        "answered": len(answered),
        "right_refusals": sum(not record.answered for record in unanswerable),
        "unanswerable": len(unanswerable),
        "wrong_refusals": sum(not record.answered for record in answerable),
        "answerable": len(answerable),
        "judged": len(judged),
        "judge_errors": sum(record.judge_error is not None for record in records),
        "correctness": sum(correctness) / len(correctness) if correctness and judged else None,
        "faithfulness": len(faithful) / len(judged) if judged else None,
        "grounded": sum(record.grounded for record in answered) / len(answered)
        if answered
        else None,
        "dropped_citations": sum(record.dropped_citations for record in records),
        "latency_ms": latency(totals),
    }


def optional_share(value: float | None) -> str:
    return "-" if value is None else share(value)


def answer_report(records: Sequence[AnswerRecord], meta: dict[str, Any]) -> Report:
    summary = answer_summary(records)
    lines = [f"# Answer evaluation: {meta['label']}", "", *meta_lines(meta), "", "## Summary", ""]
    rows = [
        ("Answered", f"{summary['answered']} of {summary['questions']}"),
        ("Right refusals", f"{summary['right_refusals']} of {summary['unanswerable']}"),
        ("Wrong refusals", f"{summary['wrong_refusals']} of {summary['answerable']}"),
        ("Correctness (share of points)", optional_share(summary["correctness"])),
        ("Faithfulness (no unsupported claim)", optional_share(summary["faithfulness"])),
        ("Grounded (at least one valid citation)", optional_share(summary["grounded"])),
        ("Dropped citations", summary["dropped_citations"]),
        ("Judged answers", f"{summary['judged']} ({summary['judge_errors']} judge errors)"),
        (
            "Answer time p50 / p95 ms",
            " / ".join(ms(value) for value in summary["latency_ms"].values()),
        ),
    ]
    lines += table(("Measure", "Value"), rows)
    lines += ["", "## Questions", ""]
    question_rows = [
        (
            record.question_id,
            "yes" if record.answered else "no",
            "yes" if record.grounded else "no",
            "-" if record.points is None else f"{sum(record.points)} of {len(record.points)}",
            "-" if record.unsupported is None else len(record.unsupported),
            ms(record.timings_ms.get("total")),
        )
        for record in records
    ]
    header = ("Question", "Answered", "Grounded", "Points", "Unsupported", "Total ms")
    lines += table(header, question_rows)
    data = {"meta": meta, "summary": summary, "records": [asdict(record) for record in records]}
    return Report(data, "\n".join(lines) + "\n")


def write_report(report: Report, folder: Path, stem: str) -> list[Path]:
    folder.mkdir(parents=True, exist_ok=True)
    data_path = folder / f"{stem}.json"
    text_path = folder / f"{stem}.md"
    data_path.write_text(json.dumps(report.data, indent=2, ensure_ascii=False) + "\n")
    text_path.write_text(report.markdown)
    return [data_path, text_path]
