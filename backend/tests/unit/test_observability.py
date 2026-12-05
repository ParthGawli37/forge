import json
import logging

import httpx
import pytest

from forge_app.platform.observability import JsonFormatter, request_id_var

pytestmark = pytest.mark.anyio


async def test_every_response_gets_a_request_id(unit_client: httpx.AsyncClient) -> None:
    response = await unit_client.get("/anything")

    assert len(response.headers["x-request-id"]) == 32


async def test_a_well_formed_incoming_request_id_is_kept(unit_client: httpx.AsyncClient) -> None:
    response = await unit_client.get("/anything", headers={"x-request-id": "trace-abc-12345"})

    assert response.headers["x-request-id"] == "trace-abc-12345"


async def test_a_malformed_incoming_request_id_is_replaced(unit_client: httpx.AsyncClient) -> None:
    # Untrusted header values must not flow into logs unchecked (log injection).
    response = await unit_client.get("/anything", headers={"x-request-id": "bad id\nINFO fake"})

    assert response.headers["x-request-id"] != "bad id\nINFO fake"
    assert len(response.headers["x-request-id"]) == 32


def test_json_formatter_includes_request_id_and_extra_fields() -> None:
    record = logging.makeLogRecord({"msg": "hello", "levelname": "INFO", "name": "t"})
    record.workspace_id = "ws-1"
    token = request_id_var.set("req-123")
    try:
        line = json.loads(JsonFormatter().format(record))
    finally:
        request_id_var.reset(token)

    assert line["message"] == "hello"
    assert line["request_id"] == "req-123"
    assert line["workspace_id"] == "ws-1"
