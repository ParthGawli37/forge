import httpx
import pytest

from forge_app.main import create_app
from forge_app.settings import Settings

pytestmark = [pytest.mark.anyio, pytest.mark.integration]


async def test_health_reports_ok_when_database_is_reachable(client: httpx.AsyncClient) -> None:
    response = await client.get("/api/v1/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "ok"}


async def test_health_reports_503_when_database_is_unreachable() -> None:
    # Port 1 on localhost refuses connections immediately.
    settings = Settings(
        database_url="postgresql+asyncpg://nobody:wrong@127.0.0.1:1/missing",
        environment="test",
        health_db_timeout_seconds=1.0,
        run_worker_enabled=False,
    )
    app = create_app(settings)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            response = await client.get("/api/v1/health")

    assert response.status_code == 503
    assert response.json() == {"status": "degraded", "database": "unavailable"}
    # The failure reason stays in the logs, never in the response.
    assert "wrong" not in response.text
