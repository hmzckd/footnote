from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from footnote import __version__
from footnote.api import collections, health
from footnote.api.errors import register_error_handlers
from footnote.collections.store import CollectionStore
from footnote.config import Settings
from footnote.db.session import create_engine, session_factory


def create_app(settings: Settings) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        engine = create_engine(settings.database_url)
        app.state.collections = CollectionStore(session_factory(engine))
        try:
            yield
        finally:
            await engine.dispose()

    app = FastAPI(title="Footnote", version=__version__, lifespan=lifespan)
    app.state.settings = settings
    register_error_handlers(app)
    app.include_router(health.router)
    app.include_router(collections.router)
    return app
