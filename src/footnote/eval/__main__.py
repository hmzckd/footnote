import argparse
import asyncio
import re
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx2

from footnote.config import KeyFileMissing, Settings
from footnote.eval.client import ApiError, FootnoteApi, create_collection
from footnote.eval.judge import Judge
from footnote.eval.questions import load_questions
from footnote.eval.report import Report, answer_report, search_report, write_report
from footnote.eval.runner import VARIANTS, EvalError, Variant, load_corpus, run_answers, run_search
from footnote.models.chat import SwitchyardChat

LABEL = re.compile(r"^[a-z0-9][a-z0-9-]{0,40}$")


def label(value: str) -> str:
    if not LABEL.match(value):
        raise argparse.ArgumentTypeError("use lowercase letters, digits and dashes")
    return value


def variants(value: str) -> list[Variant]:
    names = [name.strip() for name in value.split(",") if name.strip()]
    unknown = [name for name in names if name not in VARIANTS]
    if unknown or not names:
        known = ", ".join(VARIANTS)
        raise argparse.ArgumentTypeError(f"choose from {known}")
    return [VARIANTS[name] for name in names]


def parse_args(argv: Sequence[str] | None, settings: Settings) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="python -m footnote.eval",
        description="Measure Footnote's retrieval or answers on a question set.",
    )
    parser.add_argument("mode", choices=["search", "answer"])
    parser.add_argument("--url", default=f"http://{settings.host}:{settings.port}")
    parser.add_argument(
        "--key", help="collection key; without it a new collection is made with the admin key"
    )
    parser.add_argument("--label", type=label, default="local")
    parser.add_argument("--corpus", type=Path, default=Path("eval/corpus"))
    parser.add_argument("--questions", type=Path, default=Path("eval/questions.jsonl"))
    parser.add_argument("--results", type=Path, default=Path("eval/results"))
    parser.add_argument("--variants", type=variants, default=list(VARIANTS.values()))
    parser.add_argument("--top-k", type=int, choices=range(5, 41), default=10, metavar="5-40")
    parser.add_argument(
        "--judge", default="none", help="Switchyard alias that grades the answers, or none"
    )
    parser.add_argument(
        "--wait-seconds", type=float, default=900, help="how long to wait for the corpus"
    )
    return parser.parse_args(argv)


async def collection_key(
    http: httpx2.AsyncClient, args: argparse.Namespace, settings: Settings
) -> str:
    if args.key:
        return str(args.key)
    if settings.admin_key is None:
        raise EvalError("pass --key, or set FOOTNOTE_ADMIN_KEY so a collection can be made")
    name = f"eval-{args.label}-{datetime.now(UTC):%Y%m%d-%H%M%S}"
    key = await create_collection(http, settings.admin_key.get_secret_value(), name)
    print(f"made collection {name}; run again on it with --key {key}")
    return key


def judge_chat(alias: str, settings: Settings) -> SwitchyardChat | None:
    if alias == "none":
        return None
    key = settings.switchyard_api_key()
    if not key:
        raise EvalError(
            "set FOOTNOTE_SWITCHYARD_KEY or FOOTNOTE_SWITCHYARD_KEY_FILE to a key that may use "
            "the judge alias"
        )
    return SwitchyardChat(settings.switchyard_url, key, alias, settings.model_timeout_seconds)


async def evaluate(args: argparse.Namespace, settings: Settings) -> Report:
    questions = load_questions(args.questions)
    threshold = settings.search().threshold
    timeout = httpx2.Timeout(settings.model_timeout_seconds * 3)
    async with httpx2.AsyncClient(base_url=args.url, timeout=timeout) as http:
        api = FootnoteApi(http, await collection_key(http, args, settings))
        files = await load_corpus(
            api, args.corpus, lambda: asyncio.sleep(1), args.wait_seconds, print
        )
        meta: dict[str, Any] = {
            "label": args.label,
            "date": f"{datetime.now(UTC):%Y-%m-%d %H:%M} UTC",
            "url": args.url,
            "questions": len(questions),
            "corpus_files": files,
        }
        if args.mode == "search":
            records = await run_search(
                api, questions, args.variants, args.top_k, settings.answer_sources, print
            )
            return search_report(records, threshold, meta)
        chat = judge_chat(args.judge, settings)
        meta["judge"] = chat.model if chat else "none"
        try:
            answers = await run_answers(api, questions, Judge(chat) if chat else None, print)
        finally:
            if chat is not None:
                await chat.close()
        meta["chat_model"] = next((item.chat_model for item in answers if item.chat_model), "-")
        return answer_report(answers, meta)


def main(argv: Sequence[str] | None = None) -> None:
    settings = Settings()
    args = parse_args(argv, settings)
    try:
        report = asyncio.run(evaluate(args, settings))
    except (EvalError, ApiError, KeyFileMissing, httpx2.HTTPError) as error:
        raise SystemExit(f"eval failed: {error}") from None
    stem = f"{datetime.now(UTC):%Y-%m-%d}-{args.label}-{args.mode}"
    paths = write_report(report, args.results, stem)
    print(report.markdown)
    print("wrote " + ", ".join(str(path) for path in paths))


if __name__ == "__main__":
    main()
