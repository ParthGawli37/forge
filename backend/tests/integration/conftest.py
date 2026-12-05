"""Integration tests run the real app against a real Postgres.

DATABASE_URL comes from the environment or .env (start Postgres with `docker compose up -d db`).
"""

from collections.abc import AsyncIterator

import httpx
import pytest
from fastapi import FastAPI

from forge_app.main import create_app
from forge_app.settings import Settings


@pytest.fixture
def settings() -> Settings:
    return Settings(environment="test")  # type: ignore[call-arg]  # DATABASE_URL from env


@pytest.fixture
async def app(settings: Settings) -> AsyncIterator[FastAPI]:
    app = create_app(settings)
    # httpx's ASGITransport does not run startup/shutdown, so drive the lifespan here.
    async with app.router.lifespan_context(app):
        yield app


@pytest.fixture
async def client(app: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        yield client
