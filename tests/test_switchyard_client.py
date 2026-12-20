import asyncio
from collections.abc import AsyncIterator

import httpx2
import pytest

from footnote.models.switchyard import ModelError, SwitchyardClient
from tests.support.fake_openai import FakeOpenAI, embedding


@pytest.fixture
def fake() -> FakeOpenAI:
    return FakeOpenAI()


@pytest.fixture
async def client(fake: FakeOpenAI) -> AsyncIterator[SwitchyardClient]:
    transport = httpx2.ASGITransport(app=fake.app())
    switchyard = SwitchyardClient(
        base_url="http://switchyard/v1",
        api_key="sk-sy-test",
        embedding_model="embed",
        timeout_seconds=5,
        http_client=httpx2.AsyncClient(transport=transport),
    )
    yield switchyard
    await switchyard.close()


async def test_embeddings_come_back_in_input_order(
    client: SwitchyardClient, fake: FakeOpenAI
) -> None:
    vectors = await client.embed(["first text", "second text"])

    assert vectors == [embedding("first text"), embedding("second text")]
    request = fake.requests[0]
    assert request["model"] == "embed"
    assert request["encoding_format"] == "float"
    assert request["authorization"] == "Bearer sk-sy-test"


@pytest.mark.parametrize(
    ("status", "retryable"),
    [(429, True), (500, True), (502, True), (503, True), (400, False), (401, False), (403, False)],
)
async def test_an_error_from_switchyard_says_whether_a_retry_can_help(
    client: SwitchyardClient, fake: FakeOpenAI, status: int, retryable: bool
) -> None:
    fake.failures.append(status)

    with pytest.raises(ModelError) as raised:
        await client.embed(["text"])

    assert raised.value.retryable is retryable
    assert len(fake.requests) == 1


async def test_vectors_of_the_wrong_size_are_refused(fake: FakeOpenAI) -> None:
    fake.dimensions = 8
    transport = httpx2.ASGITransport(app=fake.app())
    client = SwitchyardClient(
        "http://switchyard/v1", "key", "embed", 5, httpx2.AsyncClient(transport=transport)
    )

    with pytest.raises(ModelError, match="1024") as raised:
        await client.embed(["text"])
    assert raised.value.retryable is False
    await client.close()


async def test_an_unreachable_switchyard_is_a_model_error() -> None:
    client = SwitchyardClient("http://127.0.0.1:9/v1", "key", "embed", 2)

    with pytest.raises(ModelError) as raised:
        await client.embed(["text"])
    assert raised.value.retryable is True
    await client.close()


async def test_a_timeout_can_be_retried() -> None:
    held: list[asyncio.StreamWriter] = []

    async def never_answer(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        held.append(writer)

    server = await asyncio.start_server(never_answer, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    client = SwitchyardClient(f"http://127.0.0.1:{port}/v1", "key", "embed", 0.2)

    with pytest.raises(ModelError, match="timed out") as raised:
        await client.embed(["text"])
    assert raised.value.retryable is True
    await client.close()
    server.close()
