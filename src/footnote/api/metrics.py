from fastapi import APIRouter, Request
from fastapi.responses import Response
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from sqlalchemy.exc import InterfaceError, OperationalError

from footnote.documents.store import DocumentStore
from footnote.metrics import ApiMetrics

router = APIRouter()


@router.get("/metrics", include_in_schema=False)
async def metrics(request: Request) -> Response:
    collected: ApiMetrics = request.app.state.metrics
    store: DocumentStore = request.app.state.documents
    try:
        collected.queue(await store.count_by_status(), await store.oldest_due_seconds())
    except OperationalError, InterfaceError:
        collected.database_up.set(0)
    return Response(generate_latest(collected.registry), media_type=CONTENT_TYPE_LATEST)
