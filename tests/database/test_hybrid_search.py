from collections.abc import AsyncIterator

import pytest
from httpx2 import AsyncClient
from sqlalchemy.ext.asyncio import AsyncEngine

from footnote.config import Settings
from footnote.models.switchyard import SwitchyardClient
from footnote.worker.worker import Worker
from tests.database.conftest import bearer, client_for, new_collection, upload
from tests.support.fake_openai import FakeOpenAI

ERRORS = (
    b"# Error codes\n\n| Code | Status | Meaning |\n|---|---|---|\n"
    b"| ORDER_NOT_PENDING | 409 | The order is no longer pending, so it cannot be paid. |\n"
    b"| STOCK_TOO_LOW | 409 | There are not enough items left. |\n"
)
FAQ = (
    b"# Questions\n\nWhy do I need a key? Why do I see a 401? "
    b"Ask a question and the answer cites the passages it used.\n"
)
SUPPORT = (
    b"# Support\n\nIf I do not know why something failed, "
    b"I ask a question and wait for an answer from the team.\n"
)
KEYS = (
    b"# Keys\n\nWhy do I need two keys? "
    b"Given one key per team, I can retrieve only my own passages.\n"
)
CODE_QUESTION = "Why do I get ORDER_NOT_PENDING?"


@pytest.fixture
async def api(
    database_settings: Settings, engine: AsyncEngine, embedder: SwitchyardClient
) -> AsyncIterator[AsyncClient]:
    async with client_for(database_settings, embedder) as client:
        yield client


async def ready_collection(
    api: AsyncClient, worker: Worker, name: str, documents: dict[str, bytes]
) -> str:
    key = await new_collection(api, name)
    for filename, content in documents.items():
        await upload(api, key, filename, content)
    while await worker.run_once():
        pass
    return key


DOCUMENTS = {"errors.md": ERRORS, "faq.md": FAQ, "support.md": SUPPORT, "keys.md": KEYS}
GETTING_STARTED = (
    b"# Getting started\n\nGet a key, get the code, get the compose file running, "
    b"then get your first answer.\n"
)
SETUP = b"# Setup\n\nGet Docker, get uv, then get the code.\n"


async def search(api: AsyncClient, key: str, **body: object) -> dict[str, object]:
    response = await api.post("/search", json=body, headers=bearer(key))
    assert response.status_code == 200, response.text
    result: dict[str, object] = response.json()
    return result


def results(body: dict[str, object]) -> list[dict[str, object]]:
    hits = body["results"]
    assert isinstance(hits, list)
    return hits


def by_file(body: dict[str, object]) -> dict[str, dict[str, object]]:
    return {str(hit["filename"]): hit for hit in results(body)}


async def test_an_error_code_found_by_its_words_comes_first(
    api: AsyncClient, worker: Worker
) -> None:
    key = await ready_collection(api, worker, "portfolio", DOCUMENTS)

    hits = results(await search(api, key, question=CODE_QUESTION, top_k=1))

    assert [hit["filename"] for hit in hits] == ["errors.md"]


async def test_each_hit_shows_both_ranks_and_the_rrf_score(
    api: AsyncClient, worker: Worker
) -> None:
    key = await ready_collection(api, worker, "portfolio", DOCUMENTS)

    body = await search(api, key, question=CODE_QUESTION)

    assert body["mode"] == "hybrid"
    files = by_file(body)
    errors, faq = files["errors.md"], files["faq.md"]
    assert errors["vector_rank"] == 4
    assert errors["text_rank"] == 1
    assert float(str(errors["text_score"])) > 0
    assert float(str(errors["rrf_score"])) == pytest.approx(1 / 64 + 1 / 61)
    assert faq["vector_rank"] == 1
    assert faq["text_rank"] is None
    assert faq["text_score"] is None
    assert float(str(faq["rrf_score"])) == pytest.approx(1 / 61)
    assert [hit["filename"] for hit in results(body)] == [
        "errors.md",
        "faq.md",
        "support.md",
        "keys.md",
    ]


async def test_a_question_of_stop_words_uses_the_vectors_alone(
    api: AsyncClient, worker: Worker
) -> None:
    key = await ready_collection(api, worker, "portfolio", DOCUMENTS)

    hits = results(await search(api, key, question="Why do I?"))

    assert len(hits) == 4
    assert all(hit["text_rank"] is None for hit in hits)


async def test_the_words_of_another_collection_are_not_searched(
    api: AsyncClient, worker: Worker
) -> None:
    mine = await ready_collection(api, worker, "mine", {"faq.md": FAQ})
    await ready_collection(api, worker, "theirs", {"errors.md": ERRORS})

    hits = results(await search(api, mine, question=CODE_QUESTION))

    assert [hit["filename"] for hit in hits] == ["faq.md"]


async def test_vector_mode_ignores_the_words(
    api: AsyncClient,
    worker: Worker,
    database_settings: Settings,
    embedder: SwitchyardClient,
) -> None:
    key = await ready_collection(api, worker, "portfolio", DOCUMENTS)
    settings = database_settings.model_copy(update={"search_mode": "vector"})

    async with client_for(settings, embedder) as vector_only:
        body = await search(vector_only, key, question=CODE_QUESTION)

    assert body["mode"] == "vector"
    hits = results(body)
    assert hits[-1]["filename"] == "errors.md"
    assert all(hit["text_rank"] is None for hit in hits)


async def test_text_mode_does_not_embed_the_question(
    api: AsyncClient,
    worker: Worker,
    fake: FakeOpenAI,
    database_settings: Settings,
    embedder: SwitchyardClient,
) -> None:
    key = await ready_collection(api, worker, "portfolio", DOCUMENTS)
    settings = database_settings.model_copy(update={"search_mode": "text"})
    embedded = len(fake.requests)

    async with client_for(settings, embedder) as text_only:
        body = await search(text_only, key, question=CODE_QUESTION)

    assert len(fake.requests) == embedded
    hits = results(body)
    assert [hit["filename"] for hit in hits] == ["errors.md"]
    assert hits[0]["vector_rank"] is None
    timings = body["timings_ms"]
    assert isinstance(timings, dict)
    assert timings["embed"] == 0.0


async def test_a_chunk_matched_only_by_a_negated_word_gets_no_text_rank(
    api: AsyncClient, worker: Worker
) -> None:
    key = await ready_collection(api, worker, "portfolio", DOCUMENTS)

    hits = results(await search(api, key, question=f"{CODE_QUESTION} -kafka"))

    assert {str(hit["filename"]) for hit in hits if hit["text_rank"] is not None} == {"errors.md"}


async def test_a_rare_word_outranks_a_common_one_in_full_text_search(
    api: AsyncClient,
    worker: Worker,
    database_settings: Settings,
    embedder: SwitchyardClient,
) -> None:
    documents = {
        "start.md": GETTING_STARTED,
        "setup.md": SETUP,
        "faq.md": FAQ,
        "keys.md": KEYS,
        "errors.md": ERRORS,
    }
    key = await ready_collection(api, worker, "portfolio", documents)
    settings = database_settings.model_copy(update={"search_mode": "text"})

    async with client_for(settings, embedder) as text_only:
        hits = results(await search(text_only, key, question=CODE_QUESTION))

    assert [hit["filename"] for hit in hits] == ["errors.md", "start.md", "setup.md"]


@pytest.mark.parametrize(
    "question",
    [
        "What's \"SKIP LOCKED\" -kafka & | ! ( ) : * <-> 'x' O'Brien's \\ ?",
        'a or b c -(d e) "f g" or -h',
        '((x)) -"y z" or',
        "-",
        "or or or",
        '""',
        "x:* y:A",
    ],
)
async def test_any_question_text_is_safe_to_search(
    api: AsyncClient, worker: Worker, question: str
) -> None:
    key = await ready_collection(api, worker, "portfolio", {"faq.md": FAQ})

    response = await api.post("/search", json={"question": question}, headers=bearer(key))

    assert response.status_code == 200, response.text
