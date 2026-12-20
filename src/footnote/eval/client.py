from typing import Any

import httpx2
from pydantic import BaseModel, ConfigDict

from footnote.retrieval.search import SearchMode


class ApiError(Exception):
    pass


class Reply(BaseModel):
    model_config = ConfigDict(extra="ignore")


class DocumentState(Reply):
    id: str
    filename: str
    status: str
    error: str | None


class DocumentPage(Reply):
    data: list[DocumentState]


class SearchHit(Reply):
    filename: str
    heading_path: str | None
    vector_distance: float | None
    rerank_score: float | None


class SearchReply(Reply):
    mode: SearchMode
    embedding_model: str
    rerank_model: str | None
    reranked: bool
    answerable: bool
    results: list[SearchHit]
    timings_ms: dict[str, float]


class AnswerSource(Reply):
    filename: str
    heading_path: str | None
    text: str


class QueryReply(Reply):
    answer: str
    answerable: bool
    grounded: bool
    citations: list[int]
    dropped_citations: int
    reranked: bool
    chat_model: str | None
    sources: list[AnswerSource]
    timings_ms: dict[str, float | None]


class CreatedCollection(Reply):
    name: str
    key: str


def bearer(key: str) -> dict[str, str]:
    return {"authorization": f"Bearer {key}"}


def checked(response: httpx2.Response) -> Any:
    if response.is_success:
        return response.json()
    try:
        body = response.json()
        detail = f"{body.get('code')}: {body.get('detail')}"
    except ValueError:
        detail = response.text[:200]
    raise ApiError(
        f"{response.request.method} {response.request.url.path}: {response.status_code} {detail}"
    )


async def create_collection(http: httpx2.AsyncClient, admin_key: str, name: str) -> str:
    response = await http.post("/collections", json={"name": name}, headers=bearer(admin_key))
    return CreatedCollection.model_validate(checked(response)).key


class FootnoteApi:
    def __init__(self, http: httpx2.AsyncClient, key: str) -> None:
        self.http = http
        self.headers = bearer(key)

    async def upload(self, filename: str, content: bytes) -> DocumentState:
        response = await self.http.post(
            "/documents", files={"file": (filename, content)}, headers=self.headers
        )
        return DocumentState.model_validate(checked(response))

    async def documents(self) -> list[DocumentState]:
        response = await self.http.get("/documents", params={"limit": 500}, headers=self.headers)
        return DocumentPage.model_validate(checked(response)).data

    async def search(
        self, question: str, top_k: int, mode: SearchMode, rerank: bool
    ) -> SearchReply:
        body = {"question": question, "top_k": top_k, "mode": mode, "rerank": rerank}
        response = await self.http.post("/search", json=body, headers=self.headers)
        return SearchReply.model_validate(checked(response))

    async def query(self, question: str) -> QueryReply:
        response = await self.http.post("/query", json={"question": question}, headers=self.headers)
        return QueryReply.model_validate(checked(response))
