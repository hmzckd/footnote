from fastapi import FastAPI

from footnote import __version__
from footnote.api import health
from footnote.config import Settings


def create_app(settings: Settings) -> FastAPI:
    app = FastAPI(title="Footnote", version=__version__)
    app.state.settings = settings
    app.include_router(health.router)
    return app
