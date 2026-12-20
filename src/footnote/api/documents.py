import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, File, Query, Request, Response, UploadFile
from pydantic import BaseModel, ConfigDict

from footnote.api.auth import CollectionDep
from footnote.config import Settings
from footnote.db.models import Document
from footnote.documents.store import DocumentStore, Upload
from footnote.ingest.types import EmptyDocument, UnsupportedType, clean_filename, detect_type
from footnote.problems import not_found, too_large, unprocessable, unsupported_type

router = APIRouter(prefix="/documents")

MULTIPART_OVERHEAD = 64 * 1024


class DocumentView(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    filename: str
    content_type: str
    size_bytes: int
    status: str
    attempts: int
    next_attempt_at: datetime
    error: str | None
    chunk_count: int | None
    embedding_model: str | None
    chunker: str | None
    created_at: datetime
    updated_at: datetime


class DocumentList(BaseModel):
    data: list[DocumentView]


def documents(request: Request) -> DocumentStore:
    store: DocumentStore = request.app.state.documents
    return store


def check_declared_size(request: Request, limit: int) -> None:
    declared = request.headers.get("content-length")
    if declared is not None and declared.isdigit() and int(declared) > limit + MULTIPART_OVERHEAD:
        raise too_large(limit)


async def read_limited(file: UploadFile, limit: int) -> bytes:
    content = await file.read(limit + 1)
    if len(content) > limit:
        raise too_large(limit)
    return content


def missing(document_id: uuid.UUID) -> Exception:
    return not_found("document_not_found", f"No document with id {document_id}.")


@router.post("", status_code=202, responses={200: {"model": DocumentView}})
async def upload_document(
    request: Request,
    response: Response,
    collection: CollectionDep,
    file: Annotated[UploadFile, File()],
) -> DocumentView:
    settings: Settings = request.app.state.settings
    check_declared_size(request, settings.max_upload_bytes)
    filename = clean_filename(file.filename or "")
    if not filename:
        raise unprocessable("invalid_filename", "The file needs a name.")
    content = await read_limited(file, settings.max_upload_bytes)
    try:
        content_type = detect_type(filename, content)
    except EmptyDocument:
        raise unprocessable("empty_document", "The file is empty.") from None
    except UnsupportedType as error:
        raise unsupported_type(str(error)) from None

    document, created = await documents(request).add(
        Upload(collection.id, filename, content_type, content)
    )
    response.status_code = 202 if created else 200
    response.headers["location"] = f"/documents/{document.id}"
    return DocumentView.model_validate(document)


@router.get("")
async def list_documents(
    request: Request,
    collection: CollectionDep,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> DocumentList:
    rows = await documents(request).list(collection.id, limit, offset)
    return DocumentList(data=[DocumentView.model_validate(row) for row in rows])


@router.get("/{document_id}")
async def get_document(
    request: Request, collection: CollectionDep, document_id: uuid.UUID
) -> DocumentView:
    document: Document | None = await documents(request).get(collection.id, document_id)
    if document is None:
        raise missing(document_id)
    return DocumentView.model_validate(document)


@router.delete("/{document_id}", status_code=204)
async def delete_document(
    request: Request, collection: CollectionDep, document_id: uuid.UUID
) -> Response:
    if not await documents(request).delete(collection.id, document_id):
        raise missing(document_id)
    return Response(status_code=204)
