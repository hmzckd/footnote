from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from footnote import __version__
from footnote.api import collections, documents, health, search
from footnote.api.errors import register_error_handlers
from footnote.collections.store import CollectionStore
from footnote.config import Settings
from footnote.db.session import create_engine, session_factory
from footnote.documents.store import DocumentStore
from footnote.models.rerank import Reranker, SwitchyardReranker
from footnote.models.switchyard import Embedder, SwitchyardClient
from footnote.retrieval.hybrid import HybridSearch
from footnote.retrieval.search import Searcher


def create_app(
    settings: Settings, embedder: Embedder | None = None, reranker: Reranker | None = None
) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        engine = create_engine(settings.database_url)
        sessions = session_factory(engine)
        app.state.collections = CollectionStore(sessions)
        app.state.documents = DocumentStore(sessions)
        key = settings.switchyard_key.get_secret_value()
        client = None
        if embedder is None and key:
            client = SwitchyardClient(
                base_url=settings.switchyard_url,
                api_key=key,
                embedding_model=settings.embedding_model,
                timeout_seconds=settings.model_timeout_seconds,
            )
        own_reranker = None
        if reranker is None and key and settings.rerank_model:
            own_reranker = SwitchyardReranker(
                base_url=settings.switchyard_url,
                api_key=key,
                model=settings.rerank_model,
                timeout_seconds=settings.rerank_timeout_seconds,
            )
        question_embedder = embedder or client
        chunk_reranker = (reranker or own_reranker) if settings.rerank_model else None
        app.state.searcher = None
        if question_embedder is not None:
            app.state.searcher = Searcher(
                question_embedder,
                HybridSearch(sessions, settings.hnsw()),
                settings.query_instruction,
                settings.search(),
                chunk_reranker,
            )
        try:
            yield
        finally:
            if client is not None:
                await client.close()
            if own_reranker is not None:
                await own_reranker.close()
            await engine.dispose()

    app = FastAPI(title="Footnote", version=__version__, lifespan=lifespan)
    app.state.settings = settings
    register_error_handlers(app)
    app.include_router(health.router)
    app.include_router(collections.router)
    app.include_router(documents.router)
    app.include_router(search.router)
    return app
