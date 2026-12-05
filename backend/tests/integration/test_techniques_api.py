"""Test-design techniques over HTTP: signed-in only, bounded input, plain 422 messages."""

import pytest
from fastapi import FastAPI

from tests.integration.conftest import make_client
from tests.integration.helpers import register_actor

pytestmark = [pytest.mark.anyio, pytest.mark.integration]

BASE = "/api/v1/techniques"


async def test_techniques_require_sign_in(app: FastAPI) -> None:
    async with make_client(app) as anonymous:
        response = await anonymous.post(f"{BASE}/risk", json={"likelihood": 1, "impact": 1})
        assert response.status_code == 401


async def test_each_technique(app: FastAPI) -> None:
    ada = await register_actor(app, "Ada")
    c = ada.client

    values = (await c.post(f"{BASE}/boundaries", json={"min": 1, "max": 100})).json()
    assert [v["value"] for v in values] == ["0", "1", "2", "99", "100", "101"]

    parts = await c.post(f"{BASE}/partitions", json={"min": "0.5", "max": 10, "step": "0.5"})
    assert [p["valid"] for p in parts.json()] == [False, True, False]

    pw = (
        await c.post(
            f"{BASE}/pairwise",
            json={
                "parameters": {
                    "browser": ["chrome", "firefox"],
                    "os": ["win", "mac"],
                    "lang": ["en", "de"],
                }
            },
        )
    ).json()
    assert pw["parameters"] == ["browser", "os", "lang"] and pw["all_combinations"] == 8
    assert len(pw["rows"]) == 4

    rules = (await c.post(f"{BASE}/decision-table", json={"conditions": ["a", "b"]})).json()
    assert rules == [
        {"a": True, "b": True},
        {"a": True, "b": False},
        {"a": False, "b": True},
        {"a": False, "b": False},
    ]

    risk = (await c.post(f"{BASE}/risk", json={"likelihood": 3, "impact": 5})).json()
    assert risk["score"] == 15 and risk["level"] == "high"
    await c.aclose()


async def test_bad_input_gets_a_plain_422(app: FastAPI) -> None:
    ada = await register_actor(app, "Ada")
    c = ada.client
    reversed_range = await c.post(f"{BASE}/boundaries", json={"min": 10, "max": 1})
    assert reversed_range.status_code == 422
    assert (
        reversed_range.json()["error"]["message"]
        == "The minimum (10) is greater than the maximum (1)."
    )

    too_many = await c.post(
        f"{BASE}/decision-table", json={"conditions": [f"c{i}" for i in range(7)]}
    )
    assert too_many.status_code == 422
    one_param = await c.post(f"{BASE}/pairwise", json={"parameters": {"x": ["a"]}})
    assert one_param.status_code == 422
    assert (await c.post(f"{BASE}/risk", json={"likelihood": 0, "impact": 9})).status_code == 422
    await c.aclose()
