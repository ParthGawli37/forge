"""Integration tests run the real app against a real Postgres.

DATABASE_URL comes from the environment or .env (start Postgres with `docker compose up -d db`).
Each test runs inside a transaction that is rolled back afterwards, so tests never see each
other's data and need no cleanup. Services still call commit(): with
join_transaction_mode="create_savepoint" a commit only releases a savepoint.
"""

import subprocess
import sys
from collections.abc import AsyncIterator, Iterator
from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from forge_app import limits
from forge_app.api import playwright as playwright_api
from forge_app.main import create_app
from forge_app.platform.auth import router as auth_router
from forge_app.platform.csrf import CSRF_HEADER
from forge_app.settings import Settings

BACKEND_DIR = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="session", autouse=True)
def migrated_database() -> None:
    """Bring the test database to the latest schema once per test run."""
    subprocess.run(  # fixed arguments, no user input
        [sys.executable, "-m", "alembic", "upgrade", "head"], cwd=BACKEND_DIR, check=True
    )


@pytest.fixture(autouse=True)
def reset_rate_limits() -> Iterator[None]:
    yield
    for limiter in (
        auth_router.login_by_ip,
        auth_router.login_by_email,
        auth_router.register_by_ip,
        auth_router.google_by_ip,
        playwright_api.imports_by_user,
        *limits.ALL,
    ):
        limiter.reset()


@pytest.fixture
def settings() -> Settings:
    # Tests talk plain http to the ASGI app, and httpx would not send a Secure cookie over it.
    # The run worker is driven by the tests (``drain_runs``), not by a background task.
    # Model connections are off by default; the tests keep them on so that code stays covered
    # (test_models_switch.py covers the default).
    return Settings(  # type: ignore[call-arg]
        environment="test",
        session_cookie_secure=False,
        run_worker_enabled=False,
        model_providers_enabled=True,
    )


@pytest.fixture
async def app(settings: Settings) -> AsyncIterator[FastAPI]:
    app = create_app(settings)
    async with app.router.lifespan_context(app):
        engine: AsyncEngine = app.state.engine
        async with engine.connect() as connection:
            transaction = await connection.begin()
            app.state.sessionmaker = async_sessionmaker(
                bind=connection, expire_on_commit=False, join_transaction_mode="create_savepoint"
            )
            try:
                yield app
            finally:
                await transaction.rollback()


@pytest.fixture
async def db(app: FastAPI) -> AsyncIterator[AsyncSession]:
    """A session inside the test's transaction, for arranging data and checking results."""
    sessionmaker: async_sessionmaker[AsyncSession] = app.state.sessionmaker
    async with sessionmaker() as session:
        yield session


def make_client(app: FastAPI) -> httpx.AsyncClient:
    """A browser-like client: keeps cookies and sends the frontend's CSRF header."""
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://test",
        headers={CSRF_HEADER: "1"},
    )


@pytest.fixture
async def client(app: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    async with make_client(app) as client:
        yield client
