import httpx2
from httpx2 import AsyncClient

from footnote.config import Settings
from footnote.models.chat import SwitchyardChat
from footnote.models.rerank import SwitchyardReranker
from footnote.models.switchyard import SwitchyardClient
from footnote.worker.worker import Worker
from tests.database.conftest import bearer, client_for, new_collection, upload
from tests.database.test_query_stream import stream
from tests.database.test_rerank_search import LOCKED, UNRELATED
from tests.database.test_search_api import ready_collection, search
from tests.support.fake_openai import FakeOpenAI
from tests.support.prometheus import value


async def scrape(api: AsyncClient) -> str:
    response = await api.get("/metrics")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/plain")
    return response.text


async def ask(api: AsyncClient, key: str, question: str) -> httpx2.Response:
    return await api.post("/query", json={"question": question}, headers=bearer(key))


async def test_every_series_starts_at_zero(api: AsyncClient) -> None:
    text = await scrape(api)

    for result in ("grounded", "ungrounded", "not_found", "failed", "abandoned"):
        assert value(text, "footnote_answers_total", result=result) == 0
    for model in ("embed", "rerank", "chat"):
        assert value(text, "footnote_model_errors_total", model=model) == 0
    labels = {"endpoint": "search", "mode": "hybrid", "reranked": "true"}
    assert value(text, "footnote_searches_total", **labels) == 0
    assert value(text, "footnote_stage_seconds_count", endpoint="query", stage="first_token") == 0
    assert value(text, "footnote_citations_total", kind="dropped") == 0


async def test_a_search_counts_its_mode_and_times_its_stages(
    api: AsyncClient, worker: Worker
) -> None:
    key = await ready_collection(api, worker, "portfolio")

    await search(api, key, question=LOCKED)
    await search(api, key, question=LOCKED, mode="text", rerank=False)

    text = await scrape(api)
    hybrid = {"endpoint": "search", "mode": "hybrid", "reranked": "true"}
    assert value(text, "footnote_searches_total", **hybrid) == 1
    words = {"endpoint": "search", "mode": "text", "reranked": "false"}
    assert value(text, "footnote_searches_total", **words) == 1
    count = "footnote_stage_seconds_count"
    assert value(text, count, endpoint="search", stage="embed") == 1
    assert value(text, count, endpoint="search", stage="search") == 2
    assert value(text, count, endpoint="search", stage="rerank") == 1


async def test_a_failed_reranker_is_a_model_error_but_the_search_goes_on(
    api: AsyncClient, worker: Worker, fake: FakeOpenAI
) -> None:
    key = await ready_collection(api, worker, "portfolio")
    fake.rerank_failures.append(503)

    await search(api, key, question=LOCKED)

    text = await scrape(api)
    assert value(text, "footnote_model_errors_total", model="rerank") == 1
    fused = {"endpoint": "search", "mode": "hybrid", "reranked": "false"}
    assert value(text, "footnote_searches_total", **fused) == 1


async def test_a_failed_embedding_is_a_model_error(api: AsyncClient, fake: FakeOpenAI) -> None:
    key = await new_collection(api, "portfolio")
    fake.failures.append(400)

    response = await api.post("/search", json={"question": "q"}, headers=bearer(key))

    assert response.status_code == 502
    assert value(await scrape(api), "footnote_model_errors_total", model="embed") == 1


async def test_a_grounded_answer_counts_its_citations_tokens_and_time(
    api: AsyncClient, worker: Worker
) -> None:
    key = await ready_collection(api, worker, "portfolio")

    assert (await ask(api, key, LOCKED)).status_code == 200

    text = await scrape(api)
    assert value(text, "footnote_answers_total", result="grounded") == 1
    assert value(text, "footnote_citations_total", kind="valid") == 2
    assert value(text, "footnote_answer_tokens_total", direction="prompt") > 0
    assert value(text, "footnote_answer_tokens_total", direction="completion") == 10
    query = {"endpoint": "query", "mode": "hybrid", "reranked": "true"}
    assert value(text, "footnote_searches_total", **query) == 1
    for stage in ("embed", "search", "rerank", "answer", "total"):
        assert value(text, "footnote_stage_seconds_count", endpoint="query", stage=stage) == 1
    assert value(text, "footnote_stage_seconds_count", endpoint="query", stage="first_token") == 0


async def test_an_unanswerable_question_counts_as_not_found_without_tokens(
    api: AsyncClient, worker: Worker
) -> None:
    key = await ready_collection(api, worker, "portfolio")

    await ask(api, key, UNRELATED)

    text = await scrape(api)
    assert value(text, "footnote_answers_total", result="not_found") == 1
    assert value(text, "footnote_answer_tokens_total", direction="prompt") == 0
    assert value(text, "footnote_stage_seconds_count", endpoint="query", stage="answer") == 0


async def test_an_invalid_citation_is_counted_as_dropped(
    api: AsyncClient, worker: Worker, fake: FakeOpenAI
) -> None:
    key = await ready_collection(api, worker, "portfolio")
    fake.chat_reply = "Orders are locked [9]."

    await ask(api, key, LOCKED)

    text = await scrape(api)
    assert value(text, "footnote_citations_total", kind="dropped") == 1
    assert value(text, "footnote_answers_total", result="ungrounded") == 1


async def test_a_failed_chat_model_counts_a_failed_answer(
    api: AsyncClient, worker: Worker, fake: FakeOpenAI
) -> None:
    key = await ready_collection(api, worker, "portfolio")
    fake.chat_failures.append(503)

    assert (await ask(api, key, LOCKED)).status_code == 502

    text = await scrape(api)
    assert value(text, "footnote_answers_total", result="failed") == 1
    assert value(text, "footnote_model_errors_total", model="chat") == 1


async def test_a_streamed_answer_records_its_first_token(api: AsyncClient, worker: Worker) -> None:
    key = await ready_collection(api, worker, "portfolio")

    await stream(api, key, LOCKED)

    text = await scrape(api)
    assert value(text, "footnote_answers_total", result="grounded") == 1
    assert value(text, "footnote_stage_seconds_count", endpoint="query", stage="first_token") == 1
    assert value(text, "footnote_answers_total", result="abandoned") == 0


async def test_a_stream_that_fails_midway_counts_a_failed_answer(
    api: AsyncClient, worker: Worker, fake: FakeOpenAI
) -> None:
    key = await ready_collection(api, worker, "portfolio")
    fake.chat_reply = "one two three four"
    fake.chat_fail_after_tokens = 2

    await stream(api, key, LOCKED)

    text = await scrape(api)
    assert value(text, "footnote_answers_total", result="failed") == 1
    assert value(text, "footnote_answers_total", result="abandoned") == 0


async def test_the_queue_is_read_from_the_database(api: AsyncClient, worker: Worker) -> None:
    key = await new_collection(api, "portfolio")
    await upload(api, key, "a.md", b"# A\n\nOne.\n")
    await upload(api, key, "b.md", b"# B\n\nTwo.\n")

    before = await scrape(api)
    while await worker.run_once():
        pass
    after = await scrape(api)

    assert value(before, "footnote_documents", status="queued") == 2
    assert value(before, "footnote_queue_oldest_due_seconds") >= 0
    assert value(after, "footnote_documents", status="queued") == 0
    assert value(after, "footnote_documents", status="ready") == 2
    assert value(after, "footnote_queue_oldest_due_seconds") == 0
    assert value(after, "footnote_database_up") == 1


async def test_metrics_are_served_while_the_database_is_down(
    database_settings: Settings,
    embedder: SwitchyardClient,
    reranker: SwitchyardReranker,
    chat: SwitchyardChat,
) -> None:
    settings = database_settings.model_copy(
        update={"database_url": "postgresql+psycopg://footnote:footnote@127.0.0.1:1/footnote"}
    )

    async with client_for(settings, embedder, reranker, chat) as client:
        text = await scrape(client)

    assert value(text, "footnote_database_up") == 0
    assert value(text, "footnote_answers_total", result="grounded") == 0


async def test_metrics_need_no_key(api: AsyncClient) -> None:
    response = await api.get("/metrics")

    assert response.status_code == 200
