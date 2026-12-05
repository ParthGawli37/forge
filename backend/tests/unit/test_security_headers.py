import httpx
import pytest

from forge_app.main import create_app
from forge_app.platform.security_headers import API_CSP, API_HEADERS
from forge_app.settings import Settings
from tests.conftest import UNUSED_DATABASE_URL

pytestmark = pytest.mark.anyio


async def _get(environment: str, path: str, method: str = "GET") -> httpx.Response:
    app = create_app(Settings(database_url=UNUSED_DATABASE_URL, environment=environment))
    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        return await client.request(method, path)


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", "/api/v1/openapi.json"),  # success
        ("GET", "/api/v1/nope"),  # 404 from the router
        ("POST", "/api/v1/auth/logout"),  # 403 from the CSRF middleware
    ],
)
async def test_every_api_response_carries_the_security_headers(method: str, path: str) -> None:
    response = await _get("test", path, method)
    for name, value in API_HEADERS.items():
        assert response.headers[name] == value, name
    assert response.headers["content-security-policy"] == API_CSP
    assert "strict-transport-security" not in response.headers


async def test_hsts_only_in_production() -> None:
    response = await _get("production", "/api/v1/openapi.json")
    assert response.headers["strict-transport-security"].startswith("max-age=")


async def test_docs_page_has_no_api_csp_so_swagger_can_load() -> None:
    response = await _get("test", "/api/docs")
    assert response.status_code == 200
    assert "content-security-policy" not in response.headers
    assert response.headers["x-frame-options"] == "DENY"
