from typing import Protocol

import httpx2
import openai
from openai import AsyncOpenAI

EMBEDDING_DIMENSIONS = 1024


class ModelError(Exception):
    pass


class Embedder(Protocol):
    model: str

    async def embed(self, texts: list[str]) -> list[list[float]]: ...


class SwitchyardClient:
    def __init__(
        self,
        base_url: str,
        api_key: str,
        embedding_model: str,
        timeout_seconds: float,
        http_client: httpx2.AsyncClient | None = None,
    ) -> None:
        self.model = embedding_model
        self.client = AsyncOpenAI(
            base_url=base_url,
            api_key=api_key,
            timeout=timeout_seconds,
            max_retries=0,
            http_client=http_client,
        )

    async def embed(self, texts: list[str]) -> list[list[float]]:
        try:
            response = await self.client.embeddings.create(
                model=self.model, input=texts, encoding_format="float"
            )
        except openai.APIError as error:
            raise ModelError(f"embedding request failed: {error}") from error
        vectors = [item.embedding for item in sorted(response.data, key=lambda item: item.index)]
        if len(vectors) != len(texts):
            raise ModelError(f"asked for {len(texts)} embeddings, got {len(vectors)}")
        if any(len(vector) != EMBEDDING_DIMENSIONS for vector in vectors):
            raise ModelError(f"embeddings must have {EMBEDDING_DIMENSIONS} dimensions")
        return vectors

    async def close(self) -> None:
        await self.client.close()
