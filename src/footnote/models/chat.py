from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Protocol

import httpx2
import openai
from openai import AsyncOpenAI, Omit, omit
from openai.types.chat import ChatCompletionMessageParam
from openai.types.chat.completion_create_params import ResponseFormat

from footnote.models.switchyard import ModelError, model_error


@dataclass(frozen=True)
class Completion:
    text: str
    model: str
    prompt_tokens: int
    completion_tokens: int


@dataclass(frozen=True)
class Delta:
    text: str


class ChatModel(Protocol):
    model: str

    async def complete(
        self,
        messages: list[ChatCompletionMessageParam],
        max_tokens: int,
        temperature: float,
        json_object: bool = False,
    ) -> Completion: ...

    def stream(
        self, messages: list[ChatCompletionMessageParam], max_tokens: int, temperature: float
    ) -> AsyncIterator[Delta | Completion]: ...


class SwitchyardChat:
    def __init__(
        self,
        base_url: str,
        api_key: str,
        model: str,
        timeout_seconds: float,
        http_client: httpx2.AsyncClient | None = None,
    ) -> None:
        self.model = model
        self.client = AsyncOpenAI(
            base_url=base_url,
            api_key=api_key,
            timeout=timeout_seconds,
            max_retries=0,
            http_client=http_client,
        )

    async def complete(
        self,
        messages: list[ChatCompletionMessageParam],
        max_tokens: int,
        temperature: float,
        json_object: bool = False,
    ) -> Completion:
        response_format: ResponseFormat | Omit = omit
        if json_object:
            response_format = {"type": "json_object"}
        try:
            response = await self.client.chat.completions.create(
                model=self.model,
                messages=messages,
                max_tokens=max_tokens,
                temperature=temperature,
                response_format=response_format,
            )
        except openai.APIError as error:
            raise model_error("chat", error) from error
        if not response.choices:
            raise ModelError("the chat model sent no answer", retryable=False)
        usage = response.usage
        return Completion(
            text=response.choices[0].message.content or "",
            model=response.model,
            prompt_tokens=usage.prompt_tokens if usage else 0,
            completion_tokens=usage.completion_tokens if usage else 0,
        )

    async def stream(
        self, messages: list[ChatCompletionMessageParam], max_tokens: int, temperature: float
    ) -> AsyncIterator[Delta | Completion]:
        pieces: list[str] = []
        model = self.model
        prompt_tokens = completion_tokens = 0
        try:
            response = await self.client.chat.completions.create(
                model=self.model,
                messages=messages,
                max_tokens=max_tokens,
                temperature=temperature,
                stream=True,
                stream_options={"include_usage": True},
            )
            async with response:
                async for chunk in response:
                    model = chunk.model or model
                    if chunk.usage is not None:
                        prompt_tokens = chunk.usage.prompt_tokens
                        completion_tokens = chunk.usage.completion_tokens
                    for choice in chunk.choices:
                        if choice.delta.content:
                            pieces.append(choice.delta.content)
                            yield Delta(choice.delta.content)
        except openai.APIError as error:
            raise model_error("chat", error) from error
        yield Completion("".join(pieces), model, prompt_tokens, completion_tokens)

    async def close(self) -> None:
        await self.client.close()
