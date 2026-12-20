from collections.abc import AsyncIterator

import httpx2
import pytest
from openai.types.chat import ChatCompletionMessageParam

from footnote.models.chat import SwitchyardChat
from footnote.models.switchyard import ModelError
from tests.support.fake_openai import FakeOpenAI

MESSAGES: list[ChatCompletionMessageParam] = [
    {"role": "system", "content": "Answer from the sources."},
    {"role": "user", "content": '<source id="1" title="a.md">\nText.\n</source>\n\nQuestion: q'},
]


@pytest.fixture
def fake() -> FakeOpenAI:
    return FakeOpenAI()


@pytest.fixture
async def chat(fake: FakeOpenAI) -> AsyncIterator[SwitchyardChat]:
    transport = httpx2.ASGITransport(app=fake.app())
    chat = SwitchyardChat(
        "http://switchyard/v1",
        "sk-sy-test",
        "chat-smart",
        5,
        httpx2.AsyncClient(transport=transport),
    )
    yield chat
    await chat.close()


async def test_the_answer_comes_with_the_model_and_the_tokens(
    chat: SwitchyardChat, fake: FakeOpenAI
) -> None:
    completion = await chat.complete(MESSAGES, max_tokens=700, temperature=0.0)

    assert completion.text == "Source 1 is relevant [1]."
    assert completion.model == "chat-smart"
    assert completion.prompt_tokens > 0
    assert completion.completion_tokens == 5
    request = fake.chat_requests[0]
    assert (request["max_tokens"], request["temperature"]) == (700, 0.0)
    assert request["authorization"] == "Bearer sk-sy-test"


async def test_a_json_answer_can_be_asked_for(chat: SwitchyardChat, fake: FakeOpenAI) -> None:
    fake.chat_reply = '{"points": [true]}'

    completion = await chat.complete(MESSAGES, max_tokens=300, temperature=0.0, json_object=True)

    assert completion.text == '{"points": [true]}'
    assert fake.chat_requests[0]["response_format"] == {"type": "json_object"}


async def test_a_plain_answer_sends_no_response_format(
    chat: SwitchyardChat, fake: FakeOpenAI
) -> None:
    await chat.complete(MESSAGES, max_tokens=300, temperature=0.0)

    assert "response_format" not in fake.chat_requests[0]


@pytest.mark.parametrize(("status", "retryable"), [(429, True), (502, True), (400, False)])
async def test_an_error_from_switchyard_is_a_model_error(
    chat: SwitchyardChat, fake: FakeOpenAI, status: int, retryable: bool
) -> None:
    fake.chat_failures.append(status)

    with pytest.raises(ModelError, match="chat request failed") as raised:
        await chat.complete(MESSAGES, max_tokens=700, temperature=0.0)

    assert raised.value.retryable is retryable
