import asyncio
from typing import Protocol

import httpx2
from pydantic import BaseModel, ValidationError

from footnote.models.switchyard import ModelError, can_retry


class Reranker(Protocol):
    model: str

    async def rerank(self, query: str, documents: list[str]) -> list[float]: ...


class RerankResult(BaseModel):
    index: int
    relevance_score: float


class RerankResponse(BaseModel):
    results: list[RerankResult]


def scores_in_document_order(response: RerankResponse, count: int) -> list[float]:
    indexes = sorted(result.index for result in response.results)
    if indexes != list(range(count)):
        message = f"the reranker must score every document once, got indexes {indexes}"
        raise ModelError(message, retryable=False)
    scores = [0.0] * count
    for result in response.results:
        if not 0.0 <= result.relevance_score <= 1.0:
            message = (
                f"rerank scores must be between 0 and 1, got {result.relevance_score}; "
                "check the relevance setting of the alias in Switchyard"
            )
            raise ModelError(message, retryable=False)
        scores[result.index] = result.relevance_score
    return scores


class SwitchyardReranker:
    def __init__(
        self,
        base_url: str,
        api_key: str,
        model: str,
        timeout_seconds: float,
        http_client: httpx2.AsyncClient | None = None,
    ) -> None:
        self.model = model
        self.url = f"{base_url.rstrip('/')}/rerank"
        self.headers = {"authorization": f"Bearer {api_key}"}
        self.timeout_seconds = timeout_seconds
        self.client = http_client or httpx2.AsyncClient(timeout=timeout_seconds)

    async def rerank(self, query: str, documents: list[str]) -> list[float]:
        body = {"model": self.model, "query": query, "documents": documents}
        try:
            async with asyncio.timeout(self.timeout_seconds):
                response = await self.client.post(self.url, json=body, headers=self.headers)
        except (TimeoutError, httpx2.TimeoutException) as error:
            message = f"rerank request timed out after {self.timeout_seconds} s"
            raise ModelError(message, retryable=True) from error
        except httpx2.HTTPError as error:
            raise ModelError(f"rerank request failed: {error!r}", retryable=True) from error
        if response.status_code != 200:
            message = f"rerank request failed with {response.status_code}: {response.text[:300]}"
            raise ModelError(message, retryable=can_retry(response.status_code))
        try:
            parsed = RerankResponse.model_validate_json(response.content)
        except ValidationError as error:
            raise ModelError(f"unreadable rerank answer: {error}", retryable=False) from error
        return scores_in_document_order(parsed, len(documents))

    async def close(self) -> None:
        await self.client.aclose()
