from typing import Literal

from fastapi import APIRouter, Request
from pydantic import BaseModel

from footnote import __version__
from footnote.config import Settings
from footnote.documents.store import DocumentStore

router = APIRouter()


class HealthResponse(BaseModel):
    status: Literal["ok"]
    version: str
    embedding_model: str
    stale_documents: int
    warnings: list[str]


@router.get("/health")
async def health(request: Request) -> HealthResponse:
    settings: Settings = request.app.state.settings
    store: DocumentStore = request.app.state.documents
    others = await store.other_embedding_models(settings.embedding_model)
    stale = sum(others.values())
    warnings = []
    if stale:
        found = ", ".join(f"{model} ({count})" for model, count in others.items())
        warnings.append(
            f"{stale} documents were embedded with another model than "
            f"{settings.embedding_model}: {found}. Run `footnote reindex`."
        )
    return HealthResponse(
        status="ok",
        version=__version__,
        embedding_model=settings.embedding_model,
        stale_documents=stale,
        warnings=warnings,
    )
