from collections.abc import AsyncIterator
from contextlib import AbstractAsyncContextManager, asynccontextmanager, nullcontext

from fastapi import FastAPI

from footnote import __version__
from footnote.answer.answerer import Answerer
from footnote.answer.store import QueryStore
from footnote.api import collections, documents, health, metrics, query, search
from footnote.api.errors import register_error_handlers
from footnote.collections.store import CollectionStore
from footnote.config import Settings
from footnote.db.session import create_engine, session_factory
from footnote.documents.store import DocumentStore
from footnote.metrics import ApiMetrics
from footnote.models.clients import ModelClients, switchyard_clients
from footnote.retrieval.hybrid import HybridSearch
from footnote.retrieval.search import Searcher


def create_app(settings: Settings, models: ModelClients | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        engine = create_engine(settings.database_url)
        sessions = session_factory(engine)
        app.state.collections = CollectionStore(sessions)
        app.state.documents = DocumentStore(sessions)
        clients: AbstractAsyncContextManager[ModelClients] = (
            nullcontext(models) if models is not None else switchyard_clients(settings)
        )
        async with clients as model:
            reranker = model.reranker if settings.rerank_model else None
            app.state.searcher = None
            app.state.answerer = None
            if model.embedder is not None:
                app.state.searcher = Searcher(
                    model.embedder,
                    HybridSearch(sessions, settings.hnsw()),
                    settings.query_instruction,
                    settings.search(),
                    reranker,
                )
            if app.state.searcher is not None and model.chat is not None:
                app.state.answerer = Answerer(
                    app.state.searcher, model.chat, QueryStore(sessions), settings.answering()
                )
            try:
                yield
            finally:
                await engine.dispose()

    app = FastAPI(title="Footnote", version=__version__, lifespan=lifespan)
    app.state.settings = settings
    app.state.metrics = ApiMetrics()
    register_error_handlers(app)
    app.include_router(health.router)
    app.include_router(collections.router)
    app.include_router(documents.router)
    app.include_router(search.router)
    app.include_router(query.router)
    app.include_router(metrics.router)
    return app
