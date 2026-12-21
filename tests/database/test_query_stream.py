import json
from typing import Any

import httpx2
from fastapi import FastAPI
from httpx2 import AsyncClient
from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine

from footnote.answer.prompt import NOT_FOUND, REMINDER
from footnote.app import create_app
from footnote.config import Settings
from footnote.db.models import QueryRecord
from footnote.db.session import session_factory
from footnote.metrics import ApiMetrics
from footnote.models.chat import SwitchyardChat
from footnote.models.rerank import SwitchyardReranker
from footnote.models.switchyard import SwitchyardClient
from footnote.worker.worker import Worker
from tests.database.conftest import bearer, client_for
from tests.database.test_query_api import LOCKED, UNRELATED
from tests.database.test_search_api import ready_collection
from tests.support.fake_openai import FakeOpenAI
from tests.support.servers import eventually, running_server

Event = tuple[str, dict[str, Any]]


def parse_events(body: str) -> list[Event]:
    events = []
    for block in body.strip().split("\n\n"):
        fields = dict(line.split(": ", 1) for line in block.split("\n"))
        events.append((fields["event"], json.loads(fields["data"])))
    return events


async def stream(api: AsyncClient, key: str, question: str) -> list[Event]:
    response = await api.post(
        "/query", json={"question": question, "stream": True}, headers=bearer(key)
    )
    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("text/event-stream")
    assert response.headers["cache-control"] == "no-cache"
    return parse_events(response.text)


def names(events: list[Event]) -> list[str]:
    return [name for name, _ in events]


def streamed_text(events: list[Event]) -> str:
    return "".join(data["text"] for name, data in events if name == "delta")


async def records(engine: AsyncEngine) -> list[QueryRecord]:
    async with session_factory(engine)() as session:
        return list((await session.scalars(select(QueryRecord))).all())


async def test_sources_come_first_then_the_words_then_the_summary(
    api: AsyncClient, worker: Worker, fake: FakeOpenAI
) -> None:
    key = await ready_collection(api, worker, "portfolio")

    events = await stream(api, key, LOCKED)

    assert names(events)[0] == "sources"
    assert names(events)[-1] == "done"
    assert set(names(events)[1:-1]) == {"delta"}
    sources = events[0][1]
    assert sources["answerable"] is True
    assert sources["reranked"] is True
    assert [source["id"] for source in sources["sources"]] == [1, 2, 3]
    assert streamed_text(events) == "Source 1 is relevant [1]. Source 2 is relevant [2]."
    done = events[-1][1]
    assert done["id"] == sources["id"]
    assert done["answer"] == streamed_text(events)
    assert done["citations"] == [1, 2]
    assert done["grounded"] is True
    assert done["usage"]["completion_tokens"] == 10
    assert done["timings_ms"]["first_token"] > 0
    request = fake.chat_requests[0]
    assert request["stream"] is True
    assert request["stream_options"] == {"include_usage": True}


async def test_a_streamed_answer_repeats_the_rules_after_the_sources(
    api: AsyncClient, worker: Worker, fake: FakeOpenAI
) -> None:
    key = await ready_collection(api, worker, "portfolio")

    await stream(api, key, LOCKED)

    assert fake.user_prompt().endswith(f"</source>\n\n{REMINDER}\n\nQuestion: {LOCKED}")


async def test_a_streamed_answer_follows_the_repeat_rules_setting(
    database_settings: Settings,
    api: AsyncClient,
    worker: Worker,
    fake: FakeOpenAI,
    embedder: SwitchyardClient,
    reranker: SwitchyardReranker,
    chat: SwitchyardChat,
) -> None:
    key = await ready_collection(api, worker, "portfolio")
    settings = database_settings.model_copy(update={"answer_repeat_rules": False})

    async with client_for(settings, embedder, reranker, chat) as client:
        await stream(client, key, LOCKED)

    assert fake.user_prompt().endswith(f"</source>\n\nQuestion: {LOCKED}")


async def test_citations_are_checked_when_the_stream_ends(
    api: AsyncClient, worker: Worker, fake: FakeOpenAI
) -> None:
    key = await ready_collection(api, worker, "portfolio")
    fake.chat_reply = "Orders are locked with FOR UPDATE [1][7]."

    events = await stream(api, key, LOCKED)

    assert streamed_text(events) == "Orders are locked with FOR UPDATE [1][7]."
    done = events[-1][1]
    assert done["answer"] == "Orders are locked with FOR UPDATE [1]."
    assert done["dropped_citations"] == 1


async def test_an_unanswerable_question_streams_the_fixed_sentence_without_the_model(
    api: AsyncClient, worker: Worker, fake: FakeOpenAI
) -> None:
    key = await ready_collection(api, worker, "portfolio")

    events = await stream(api, key, UNRELATED)

    assert names(events) == ["sources", "delta", "done"]
    assert events[0][1]["sources"] == []
    assert events[0][1]["answerable"] is False
    assert streamed_text(events) == NOT_FOUND
    assert events[-1][1]["timings_ms"]["first_token"] is None
    assert fake.chat_requests == []


async def test_a_model_that_fails_mid_stream_ends_with_an_error_event(
    api: AsyncClient, worker: Worker, fake: FakeOpenAI, engine: AsyncEngine
) -> None:
    key = await ready_collection(api, worker, "portfolio")
    fake.chat_fail_after_tokens = 2

    events = await stream(api, key, LOCKED)

    assert names(events) == ["sources", "delta", "delta", "error"]
    assert events[-1][1]["code"] == "answer_failed"
    assert await records(engine) == []


async def test_a_model_that_fails_before_the_first_word_ends_with_an_error_event(
    api: AsyncClient, worker: Worker, fake: FakeOpenAI
) -> None:
    key = await ready_collection(api, worker, "portfolio")
    fake.chat_failures.append(503)

    events = await stream(api, key, LOCKED)

    assert names(events) == ["sources", "error"]
    assert "503" in events[-1][1]["detail"]


async def test_a_search_failure_is_a_plain_error_before_any_event(
    api: AsyncClient, worker: Worker, fake: FakeOpenAI
) -> None:
    key = await ready_collection(api, worker, "portfolio")
    fake.failures.append(503)

    response = await api.post(
        "/query", json={"question": LOCKED, "stream": True}, headers=bearer(key)
    )

    assert response.status_code == 502
    assert response.headers["content-type"] == "application/problem+json"


async def test_a_streamed_answer_is_recorded_with_its_first_word_time(
    api: AsyncClient, worker: Worker, engine: AsyncEngine
) -> None:
    key = await ready_collection(api, worker, "portfolio")

    events = await stream(api, key, LOCKED)

    [record] = await records(engine)
    assert str(record.id) == events[-1][1]["id"]
    assert record.answer == events[-1][1]["answer"]
    assert record.timings["first_token"] == events[-1][1]["timings_ms"]["first_token"]


async def test_a_client_that_leaves_stops_the_switchyard_request(
    database_settings: Settings, api: AsyncClient, worker: Worker, fake: FakeOpenAI
) -> None:
    key = await ready_collection(api, worker, "portfolio")
    fake.chat_reply = " ".join(["word"] * 200)
    fake.chat_token_delay_seconds = 0.02

    async with running_server(fake.app()) as switchyard:
        settings = database_settings.model_copy(
            update={
                "switchyard_url": f"{switchyard}/v1",
                "switchyard_key": SecretStr("sk-sy-test"),
            }
        )
        app = create_app(settings)
        async with (
            running_server(app) as footnote,
            httpx2.AsyncClient(base_url=footnote, timeout=10) as client,
        ):
            body = {"question": LOCKED, "stream": True}
            async with client.stream("POST", "/query", json=body, headers=bearer(key)) as response:
                async for line in response.aiter_lines():
                    if line == "event: delta":
                        break

            await eventually(lambda: fake.chat_stream_results == [False])
            await eventually(lambda: abandoned(app) == 1)

    assert 0 < fake.chat_streamed_tokens < 100


def abandoned(app: FastAPI) -> float | None:
    metrics: ApiMetrics = app.state.metrics
    return metrics.registry.get_sample_value("footnote_answers_total", {"result": "abandoned"})
