from collections.abc import AsyncIterator

import httpx
import pytest
from fastapi import FastAPI

from forge_app.main import create_app
from forge_app.settings import Settings

# Unit tests never open a connection, so any well-formed URL will do.
UNUSED_DATABASE_URL = "postgresql+asyncpg://unused:unused@127.0.0.1:1/unused"


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
def unit_app() -> FastAPI:
    """App without its lifespan: no engine, no database."""
    return create_app(Settings(database_url=UNUSED_DATABASE_URL, environment="test"))


@pytest.fixture
async def unit_client(unit_app: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    transport = httpx.ASGITransport(app=unit_app, raise_app_exceptions=False)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        yield client
