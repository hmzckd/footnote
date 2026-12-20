from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass

from footnote.config import Settings
from footnote.models.chat import ChatModel, SwitchyardChat
from footnote.models.rerank import Reranker, SwitchyardReranker
from footnote.models.switchyard import Embedder, SwitchyardClient


@dataclass(frozen=True)
class ModelClients:
    embedder: Embedder | None = None
    reranker: Reranker | None = None
    chat: ChatModel | None = None


@asynccontextmanager
async def switchyard_clients(settings: Settings) -> AsyncIterator[ModelClients]:
    key = settings.switchyard_key.get_secret_value()
    if not key:
        yield ModelClients()
        return
    url = settings.switchyard_url
    embedder = SwitchyardClient(url, key, settings.embedding_model, settings.model_timeout_seconds)
    reranker = None
    if settings.rerank_model:
        reranker = SwitchyardReranker(
            url, key, settings.rerank_model, settings.rerank_timeout_seconds
        )
    chat = SwitchyardChat(url, key, settings.chat_model, settings.model_timeout_seconds)
    try:
        yield ModelClients(embedder, reranker, chat)
    finally:
        await embedder.close()
        if reranker is not None:
            await reranker.close()
        await chat.close()
