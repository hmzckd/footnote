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


@pytest.mark.parametrize("status", [429, 500, 503])
async def test_an_error_from_switchyard_is_a_model_error(
    client: SwitchyardClient, fake: FakeOpenAI, status: int
) -> None:
    fake.failures.append(status)

    with pytest.raises(ModelError):
        await client.embed(["text"])

    assert len(fake.requests) == 1


async def test_vectors_of_the_wrong_size_are_refused(fake: FakeOpenAI) -> None:
    fake.dimensions = 8
    transport = httpx2.ASGITransport(app=fake.app())
    client = SwitchyardClient(
        "http://switchyard/v1", "key", "embed", 5, httpx2.AsyncClient(transport=transport)
    )

    with pytest.raises(ModelError, match="1024"):
        await client.embed(["text"])
    await client.close()


async def test_an_unreachable_switchyard_is_a_model_error() -> None:
    client = SwitchyardClient("http://127.0.0.1:9/v1", "key", "embed", 2)

    with pytest.raises(ModelError):
        await client.embed(["text"])
    await client.close()
