from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from datetime import timedelta
from pathlib import Path

import httpx2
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
from footnote.db.session import create_engine, session_factory
from footnote.ingest.chunking import ChunkingOptions
from footnote.models.chat import ChatModel, SwitchyardChat
from footnote.models.clients import ModelClients
from footnote.models.rerank import Reranker, SwitchyardReranker
from footnote.models.switchyard import Embedder, SwitchyardClient
from footnote.worker.queue import DocumentQueue
from footnote.worker.retries import RetryPolicy
from footnote.worker.worker import Worker
from tests.support.clock import ShiftedClock
from tests.support.fake_openai import FakeOpenAI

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
async def client_for(
    settings: Settings,
    embedder: Embedder | None = None,
    reranker: Reranker | None = None,
    chat: ChatModel | None = None,
) -> AsyncIterator[AsyncClient]:
    app: FastAPI = create_app(settings, ModelClients(embedder, reranker, chat))
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client,
    ):
        yield client


@pytest.fixture
async def api(
    database_settings: Settings,
    engine: AsyncEngine,
    embedder: SwitchyardClient,
    reranker: SwitchyardReranker,
    chat: SwitchyardChat,
) -> AsyncIterator[AsyncClient]:
    async with client_for(database_settings, embedder, reranker, chat) as client:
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


NOTES = b"# Locking\n\nOrders are locked with FOR UPDATE.\n\n## Retry\n\nThree attempts.\n"


@pytest.fixture
def fake() -> FakeOpenAI:
    return FakeOpenAI()


@pytest.fixture
async def embedder(fake: FakeOpenAI) -> AsyncIterator[SwitchyardClient]:
    client = SwitchyardClient(
        "http://switchyard/v1",
        "sk-sy-test",
        "embed",
        5,
        httpx2.AsyncClient(transport=httpx2.ASGITransport(app=fake.app())),
    )
    yield client
    await client.close()


@pytest.fixture
async def reranker(fake: FakeOpenAI) -> AsyncIterator[SwitchyardReranker]:
    reranker = SwitchyardReranker(
        "http://switchyard/v1",
        "sk-sy-test",
        "rerank",
        5,
        httpx2.AsyncClient(transport=httpx2.ASGITransport(app=fake.app())),
    )
    yield reranker
    await reranker.close()


@pytest.fixture
async def chat(fake: FakeOpenAI) -> AsyncIterator[SwitchyardChat]:
    chat = SwitchyardChat(
        "http://switchyard/v1",
        "sk-sy-test",
        "chat-smart",
        5,
        httpx2.AsyncClient(transport=httpx2.ASGITransport(app=fake.app())),
    )
    yield chat
    await chat.close()


RETRIES = RetryPolicy((timedelta(seconds=10), timedelta(seconds=60), timedelta(minutes=5)))
LEASE = timedelta(minutes=10)


@pytest.fixture
def clock() -> ShiftedClock:
    return ShiftedClock()


def make_queue(engine: AsyncEngine, clock: ShiftedClock) -> DocumentQueue:
    return DocumentQueue(session_factory(engine), LEASE, clock)


def make_worker(
    engine: AsyncEngine, embedder: Embedder, clock: ShiftedClock, retries: RetryPolicy = RETRIES
) -> Worker:
    queue = make_queue(engine, clock)
    return Worker(queue, embedder, ChunkingOptions(), retries, batch_size=32, poll_seconds=0.01)


@pytest.fixture
def worker(engine: AsyncEngine, embedder: SwitchyardClient, clock: ShiftedClock) -> Worker:
    return make_worker(engine, embedder, clock)


async def upload(api: AsyncClient, key: str, name: str, content: bytes) -> str:
    response = await api.post("/documents", files={"file": (name, content)}, headers=bearer(key))
    assert response.status_code == 202
    document_id: str = response.json()["id"]
    return document_id


async def status_of(api: AsyncClient, key: str, document_id: str) -> dict[str, object]:
    response = await api.get(f"/documents/{document_id}", headers=bearer(key))
    body: dict[str, object] = response.json()
    return body
