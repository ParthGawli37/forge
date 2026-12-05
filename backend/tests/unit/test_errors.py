import httpx
import pytest
from fastapi import FastAPI
from pydantic import BaseModel

from forge_app.platform.errors import NotFoundError

pytestmark = pytest.mark.anyio


class Payload(BaseModel):
    name: str


@pytest.fixture
def app_with_routes(unit_app: FastAPI) -> FastAPI:
    @unit_app.get("/boom/not-found")
    async def not_found() -> None:
        raise NotFoundError("Project not found.")

    @unit_app.get("/boom/crash")
    async def crash() -> None:
        raise RuntimeError("database password is hunter2")

    @unit_app.post("/boom/validate")
    async def validate(payload: Payload) -> Payload:
        return payload

    return unit_app


async def test_app_error_uses_the_standard_shape(
    app_with_routes: FastAPI, unit_client: httpx.AsyncClient
) -> None:
    response = await unit_client.get("/boom/not-found")

    assert response.status_code == 404
    assert response.json() == {"error": {"code": "not_found", "message": "Project not found."}}


async def test_unknown_route_uses_the_standard_shape(unit_client: httpx.AsyncClient) -> None:
    response = await unit_client.get("/does-not-exist")

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"


async def test_validation_error_lists_each_problem(
    app_with_routes: FastAPI, unit_client: httpx.AsyncClient
) -> None:
    response = await unit_client.post("/boom/validate", json={})

    assert response.status_code == 422
    body = response.json()["error"]
    assert body["code"] == "validation_error"
    assert body["details"][0]["location"] == ["body", "name"]


async def test_unexpected_exception_hides_internals(
    app_with_routes: FastAPI, unit_client: httpx.AsyncClient
) -> None:
    response = await unit_client.get("/boom/crash")

    assert response.status_code == 500
    assert response.json() == {
        "error": {"code": "internal_error", "message": "Something went wrong."}
    }
    assert "hunter2" not in response.text
