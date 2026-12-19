from collections.abc import AsyncIterator

import pytest
from httpx2 import ASGITransport, AsyncClient

from footnote.app import create_app
from footnote.config import Settings


@pytest.fixture
def settings() -> Settings:
    return Settings(_env_file=None)


@pytest.fixture
async def client(settings: Settings) -> AsyncIterator[AsyncClient]:
    app = create_app(settings)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield client
