from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi import FastAPI
from httpx2 import ASGITransport, AsyncClient
from pydantic import SecretStr
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine
from testcontainers.community.postgres import PostgresContainer

from footnote.app import create_app
from footnote.config import Settings
from footnote.db.session import create_engine

ALEMBIC_INI = Path(__file__).parents[2] / "alembic.ini"
ADMIN_KEY = "admin-key-for-tests-0123456789"


def alembic_config(database_url: str) -> Config:
    config = Config(ALEMBIC_INI)
    config.set_main_option("sqlalchemy.url", database_url)
    config.attributes["configure_logging"] = False
    return config


@pytest.fixture(scope="session")
def database_url() -> Iterator[str]:
    with PostgresContainer("pgvector/pgvector:pg18", driver="psycopg") as postgres:
        url = postgres.get_connection_url()
        command.upgrade(alembic_config(url), "head")
        yield url


@pytest.fixture
async def engine(database_url: str) -> AsyncIterator[AsyncEngine]:
    engine = create_engine(database_url)
    async with engine.begin() as connection:
        await connection.execute(text("TRUNCATE collections CASCADE"))
    yield engine
    await engine.dispose()


@pytest.fixture
def database_settings(database_url: str) -> Settings:
    return Settings(_env_file=None, database_url=database_url, admin_key=SecretStr(ADMIN_KEY))


@asynccontextmanager
async def client_for(settings: Settings) -> AsyncIterator[AsyncClient]:
    app: FastAPI = create_app(settings)
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client,
    ):
        yield client


@pytest.fixture
async def api(database_settings: Settings, engine: AsyncEngine) -> AsyncIterator[AsyncClient]:
    async with client_for(database_settings) as client:
        yield client


async def new_collection(api: AsyncClient, name: str) -> str:
    response = await api.post("/collections", json={"name": name}, headers=admin())
    assert response.status_code == 201
    key: str = response.json()["key"]
    return key


def admin() -> dict[str, str]:
    return {"authorization": f"Bearer {ADMIN_KEY}"}


def bearer(key: str) -> dict[str, str]:
    return {"authorization": f"Bearer {key}"}
