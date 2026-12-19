import uuid

import pytest
from httpx2 import AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from footnote.collections.keys import hash_key
from tests.database.conftest import ADMIN_KEY, admin, bearer


async def create(api: AsyncClient, name: str) -> dict[str, str]:
    response = await api.post("/collections", json={"name": name}, headers=admin())
    assert response.status_code == 201
    body: dict[str, str] = response.json()
    return body


async def test_creating_a_collection_returns_its_key_once(api: AsyncClient) -> None:
    created = await create(api, "portfolio")

    assert created["name"] == "portfolio"
    assert created["key"].startswith("fn_")
    uuid.UUID(created["id"])

    me = await api.get("/collections/me", headers=bearer(created["key"]))
    assert me.status_code == 200
    assert me.json() == {
        "id": created["id"],
        "name": "portfolio",
        "created_at": created["created_at"],
    }


async def test_only_the_hash_of_the_key_is_stored(api: AsyncClient, engine: AsyncEngine) -> None:
    created = await create(api, "portfolio")

    async with engine.connect() as connection:
        row = (await connection.execute(text("SELECT * FROM collections"))).mappings().one()

    assert row["key_hash"] == hash_key(created["key"])
    assert created["key"] not in {str(value) for value in row.values()}


async def test_names_are_unique(api: AsyncClient) -> None:
    await create(api, "portfolio")

    response = await api.post("/collections", json={"name": "portfolio"}, headers=admin())

    assert response.status_code == 409
    assert response.headers["content-type"] == "application/problem+json"
    assert response.json()["code"] == "collection_exists"


@pytest.mark.parametrize(
    "body",
    [{}, {"name": ""}, {"name": "x" * 101}, {"name": "docs", "extra": True}],
)
async def test_an_invalid_body_is_a_422_with_the_fields(
    api: AsyncClient, body: dict[str, object]
) -> None:
    response = await api.post("/collections", json=body, headers=admin())

    assert response.status_code == 422
    problem = response.json()
    assert problem["code"] == "invalid_request"
    assert problem["errors"]
    assert {"field", "message"} <= problem["errors"][0].keys()


@pytest.mark.parametrize(
    "headers",
    [{}, {"authorization": "Basic abc"}, {"authorization": "Bearer "}, bearer("wrong-admin-key")],
)
async def test_the_admin_api_needs_the_admin_key(api: AsyncClient, headers: dict[str, str]) -> None:
    response = await api.post("/collections", json={"name": "docs"}, headers=headers)

    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"
    assert response.json()["code"] == "invalid_api_key"


async def test_a_collection_key_is_not_an_admin_key(api: AsyncClient) -> None:
    created = await create(api, "portfolio")

    response = await api.post(
        "/collections", json={"name": "other"}, headers=bearer(created["key"])
    )

    assert response.status_code == 401


@pytest.mark.parametrize(
    "headers",
    [{}, bearer("fn_not-a-real-key"), bearer(ADMIN_KEY)],
    ids=["none", "unknown", "admin"],
)
async def test_collection_routes_need_a_collection_key(
    api: AsyncClient, headers: dict[str, str]
) -> None:
    response = await api.get("/collections/me", headers=headers)

    assert response.status_code == 401
    assert response.json()["code"] == "invalid_api_key"


async def test_each_key_sees_only_its_own_collection(api: AsyncClient) -> None:
    portfolio = await create(api, "portfolio")
    policies = await create(api, "policies")

    first = await api.get("/collections/me", headers=bearer(portfolio["key"]))
    second = await api.get("/collections/me", headers=bearer(policies["key"]))

    assert first.json()["name"] == "portfolio"
    assert second.json()["name"] == "policies"
