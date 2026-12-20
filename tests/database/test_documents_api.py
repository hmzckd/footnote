import hashlib
import uuid

import pytest
from httpx2 import AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from footnote.config import Settings
from tests.database.conftest import bearer, client_for, new_collection
from tests.support.pdf import make_pdf

NOTES = b"# Locking\n\nOrders are locked with FOR UPDATE.\n"


async def upload(
    api: AsyncClient, key: str, filename: str = "notes.md", content: bytes = NOTES
) -> dict[str, object]:
    response = await api.post(
        "/documents", files={"file": (filename, content)}, headers=bearer(key)
    )
    assert response.status_code in (200, 202), response.text
    body: dict[str, object] = response.json()
    return body


async def test_an_upload_is_queued_for_processing(api: AsyncClient) -> None:
    key = await new_collection(api, "portfolio")

    response = await api.post(
        "/documents", files={"file": ("notes.md", NOTES)}, headers=bearer(key)
    )

    assert response.status_code == 202
    document = response.json()
    assert response.headers["location"] == f"/documents/{document['id']}"
    assert document["filename"] == "notes.md"
    assert document["content_type"] == "text/markdown"
    assert document["size_bytes"] == len(NOTES)
    assert document["status"] == "queued"
    assert document["attempts"] == 0
    assert document["chunk_count"] is None
    assert document["embedding_model"] is None
    assert "next_attempt_at" in document
    assert "content" not in document


async def test_the_file_and_its_hash_are_stored(api: AsyncClient, engine: AsyncEngine) -> None:
    key = await new_collection(api, "portfolio")
    pdf = make_pdf("Page one", "Page two")

    document = await upload(api, key, "paper.pdf", pdf)

    async with engine.connect() as connection:
        row = (
            await connection.execute(
                text("SELECT content, sha256, content_type FROM documents WHERE id = :id"),
                {"id": uuid.UUID(str(document["id"]))},
            )
        ).one()
    assert row.content == pdf
    assert row.sha256 == hashlib.sha256(pdf).digest()
    assert row.content_type == "application/pdf"


async def test_the_same_content_twice_returns_the_first_document(api: AsyncClient) -> None:
    key = await new_collection(api, "portfolio")
    first = await upload(api, key, "notes.md")

    response = await api.post(
        "/documents", files={"file": ("copy-of-notes.md", NOTES)}, headers=bearer(key)
    )

    assert response.status_code == 200
    assert response.json()["id"] == first["id"]
    assert response.json()["filename"] == "notes.md"


async def test_the_same_content_in_another_collection_is_a_new_document(api: AsyncClient) -> None:
    first = await upload(api, await new_collection(api, "portfolio"))
    second = await upload(api, await new_collection(api, "policies"))

    assert first["id"] != second["id"]


async def test_the_list_holds_only_this_collections_documents_newest_first(
    api: AsyncClient,
) -> None:
    key = await new_collection(api, "portfolio")
    older = await upload(api, key, "older.md", b"# Older")
    newer = await upload(api, key, "newer.md", b"# Newer")
    await upload(api, await new_collection(api, "policies"), "other.md", b"# Other")

    response = await api.get("/documents", headers=bearer(key))

    assert response.status_code == 200
    assert [item["id"] for item in response.json()["data"]] == [newer["id"], older["id"]]


async def test_a_document_is_read_and_deleted_by_id(api: AsyncClient) -> None:
    key = await new_collection(api, "portfolio")
    document = await upload(api, key)

    found = await api.get(f"/documents/{document['id']}", headers=bearer(key))
    deleted = await api.delete(f"/documents/{document['id']}", headers=bearer(key))
    gone = await api.get(f"/documents/{document['id']}", headers=bearer(key))

    assert found.status_code == 200
    assert found.json() == document
    assert deleted.status_code == 204
    assert gone.status_code == 404


async def test_another_collections_document_does_not_exist_for_you(api: AsyncClient) -> None:
    owner = await new_collection(api, "portfolio")
    stranger = await new_collection(api, "policies")
    document = await upload(api, owner)

    read = await api.get(f"/documents/{document['id']}", headers=bearer(stranger))
    delete = await api.delete(f"/documents/{document['id']}", headers=bearer(stranger))
    still_there = await api.get(f"/documents/{document['id']}", headers=bearer(owner))

    assert read.status_code == 404
    assert read.json()["code"] == "document_not_found"
    assert delete.status_code == 404
    assert still_there.status_code == 200


@pytest.mark.parametrize("size", [101, 70_000], ids=["read", "declared"])
async def test_a_file_over_the_limit_is_413(
    database_settings: Settings, engine: AsyncEngine, size: int
) -> None:
    settings = database_settings.model_copy(update={"max_upload_bytes": 100})
    async with client_for(settings) as api:
        key = await new_collection(api, "portfolio")

        response = await api.post(
            "/documents", files={"file": ("big.md", b"x" * size)}, headers=bearer(key)
        )

    assert response.status_code == 413
    assert response.json()["code"] == "document_too_large"


@pytest.mark.parametrize(
    ("filename", "content", "status", "code"),
    [
        ("report.docx", b"PK\x03\x04", 415, "unsupported_type"),
        ("fake.pdf", b"plain text", 415, "unsupported_type"),
        ("empty.md", b"", 422, "empty_document"),
        ("   ", b"# Notes", 422, "invalid_filename"),
    ],
)
async def test_files_that_cannot_be_read_are_refused(
    api: AsyncClient, filename: str, content: bytes, status: int, code: str
) -> None:
    key = await new_collection(api, "portfolio")

    response = await api.post(
        "/documents", files={"file": (filename, content)}, headers=bearer(key)
    )

    assert response.status_code == status
    assert response.json()["code"] == code


async def test_the_file_field_is_required(api: AsyncClient) -> None:
    key = await new_collection(api, "portfolio")

    response = await api.post("/documents", data={"other": "x"}, headers=bearer(key))

    assert response.status_code == 422
    assert response.json()["errors"][0]["field"] == "file"


async def test_documents_need_a_collection_key(api: AsyncClient) -> None:
    response = await api.get("/documents")

    assert response.status_code == 401
