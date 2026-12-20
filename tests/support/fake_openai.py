import asyncio
import hashlib
import json
import math
import random
import re
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse

DIMENSIONS = 1024
WORD = re.compile(r"\w+")
SOURCE_ID = re.compile(r'<source id="(\d+)"')
NOT_FOUND = "I could not find this in the documents."
MID_STREAM_FAILURE = {"error": {"message": "fake failure mid-stream", "type": "server_error"}}


@lru_cache(maxsize=50_000)
def word_vector(word: str, dimensions: int) -> tuple[float, ...]:
    seed = int.from_bytes(hashlib.sha256(word.encode()).digest()[:8], "big")
    generator = random.Random(seed)
    return tuple(generator.gauss(0.0, 1.0) for _ in range(dimensions))


def embedding(text: str, dimensions: int = DIMENSIONS) -> list[float]:
    vector = [0.0] * dimensions
    for word in WORD.findall(text.lower()):
        for index, value in enumerate(word_vector(word, dimensions)):
            vector[index] += value
    length = math.sqrt(sum(value * value for value in vector)) or 1.0
    return [value / length for value in vector]


def relevance(query: str, document: str) -> float:
    asked = set(WORD.findall(query.lower()))
    if not asked:
        return 0.0
    return len(asked & set(WORD.findall(document.lower()))) / len(asked)


def cited_answer(messages: list[dict[str, str]]) -> str:
    numbers = SOURCE_ID.findall(messages[-1]["content"])
    if not numbers:
        return NOT_FOUND
    return " ".join(f"Source {number} is relevant [{number}]." for number in numbers[:2])


def chat_chunk(
    model: str, delta: dict[str, str] | None, finish_reason: str | None = None
) -> dict[str, Any]:
    choices = []
    if delta is not None:
        choices = [{"index": 0, "delta": delta, "finish_reason": finish_reason}]
    return {
        "id": "chatcmpl-fake",
        "object": "chat.completion.chunk",
        "created": 0,
        "model": model,
        "choices": choices,
    }


@dataclass
class FakeOpenAI:
    dimensions: int = DIMENSIONS
    delay_seconds: float = 0.0
    failures: list[int] = field(default_factory=list)
    requests: list[dict[str, Any]] = field(default_factory=list)
    on_embed: Any = None
    rerank_failures: list[int] = field(default_factory=list)
    rerank_requests: list[dict[str, Any]] = field(default_factory=list)
    rerank_delay_seconds: float = 0.0
    rerank_results: list[dict[str, Any]] | None = None
    chat_failures: list[int] = field(default_factory=list)
    chat_requests: list[dict[str, Any]] = field(default_factory=list)
    chat_delay_seconds: float = 0.0
    chat_reply: str | None = None
    chat_token_delay_seconds: float = 0.0
    chat_fail_after_tokens: int | None = None
    chat_streamed_tokens: int = 0
    chat_stream_results: list[bool] = field(default_factory=list)

    def app(self) -> FastAPI:
        app = FastAPI()

        @app.post("/v1/embeddings")
        async def embeddings(request: Request) -> JSONResponse:
            body = await request.json()
            body["authorization"] = request.headers.get("authorization")
            self.requests.append(body)
            if self.delay_seconds:
                await asyncio.sleep(self.delay_seconds)
            if self.on_embed is not None:
                await self.on_embed(body)
            if self.failures:
                status = self.failures.pop(0)
                return JSONResponse({"error": {"message": "fake failure"}}, status_code=status)
            texts = body["input"] if isinstance(body["input"], list) else [body["input"]]
            data = [
                {
                    "object": "embedding",
                    "index": index,
                    "embedding": embedding(text, self.dimensions),
                }
                for index, text in enumerate(texts)
            ]
            tokens = sum(len(text) // 3 for text in texts)
            return JSONResponse(
                {
                    "object": "list",
                    "data": data,
                    "model": body["model"],
                    "usage": {"prompt_tokens": tokens, "total_tokens": tokens},
                }
            )

        @app.post("/v1/rerank")
        async def rerank(request: Request) -> JSONResponse:
            body = await request.json()
            body["authorization"] = request.headers.get("authorization")
            self.rerank_requests.append(body)
            if self.rerank_delay_seconds:
                await asyncio.sleep(self.rerank_delay_seconds)
            if self.rerank_failures:
                status = self.rerank_failures.pop(0)
                return JSONResponse({"error": {"message": "fake failure"}}, status_code=status)
            results = self.rerank_results
            if results is None:
                results = sorted(
                    (
                        {"index": index, "relevance_score": relevance(body["query"], document)}
                        for index, document in enumerate(body["documents"])
                    ),
                    key=lambda result: (-result["relevance_score"], result["index"]),
                )
            tokens = sum(len(body["query"] + document) // 3 for document in body["documents"])
            return JSONResponse(
                {
                    "object": "list",
                    "model": body["model"],
                    "results": results,
                    "usage": {"prompt_tokens": tokens, "total_tokens": tokens},
                }
            )

        @app.post("/v1/chat/completions")
        async def chat(request: Request) -> Response:
            body = await request.json()
            body["authorization"] = request.headers.get("authorization")
            self.chat_requests.append(body)
            if self.chat_delay_seconds:
                await asyncio.sleep(self.chat_delay_seconds)
            if self.chat_failures:
                status = self.chat_failures.pop(0)
                return JSONResponse({"error": {"message": "fake failure"}}, status_code=status)
            text = self.chat_reply
            if text is None:
                text = cited_answer(body["messages"])
            prompt_tokens = sum(len(message["content"]) // 3 for message in body["messages"])
            completion_tokens = len(text.split())
            if body.get("stream"):
                usage = {"prompt_tokens": prompt_tokens, "completion_tokens": completion_tokens}
                return StreamingResponse(
                    self.chat_chunks(body, text, usage), media_type="text/event-stream"
                )
            return JSONResponse(
                {
                    "id": "chatcmpl-fake",
                    "object": "chat.completion",
                    "created": 0,
                    "model": body["model"],
                    "choices": [
                        {
                            "index": 0,
                            "message": {"role": "assistant", "content": text},
                            "finish_reason": "stop",
                        }
                    ],
                    "usage": {
                        "prompt_tokens": prompt_tokens,
                        "completion_tokens": completion_tokens,
                        "total_tokens": prompt_tokens + completion_tokens,
                    },
                }
            )

        return app

    async def chat_chunks(
        self, body: dict[str, Any], text: str, usage: dict[str, int]
    ) -> AsyncIterator[str]:
        words = text.split(" ")
        pieces = [word + " " for word in words[:-1]] + words[-1:]
        completed = False
        try:
            for index, piece in enumerate(pieces):
                if self.chat_fail_after_tokens is not None and index == self.chat_fail_after_tokens:
                    yield f"data: {json.dumps(MID_STREAM_FAILURE)}\n\n"
                    return
                if self.chat_token_delay_seconds:
                    await asyncio.sleep(self.chat_token_delay_seconds)
                yield f"data: {json.dumps(chat_chunk(body['model'], {'content': piece}))}\n\n"
                self.chat_streamed_tokens += 1
            yield f"data: {json.dumps(chat_chunk(body['model'], {}, 'stop'))}\n\n"
            if (body.get("stream_options") or {}).get("include_usage"):
                final = chat_chunk(body["model"], None)
                final["usage"] = usage | {"total_tokens": sum(usage.values())}
                yield f"data: {json.dumps(final)}\n\n"
            yield "data: [DONE]\n\n"
            completed = True
        finally:
            self.chat_stream_results.append(completed)

    def user_prompt(self) -> str:
        content: str = self.chat_requests[-1]["messages"][-1]["content"]
        return content

    def embedded_texts(self) -> list[str]:
        return [text for request in self.requests for text in request["input"]]
