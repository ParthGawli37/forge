"""Per-user limits on the costly endpoints: exports share one budget, other users are unaffected."""

import pytest
from fastapi import FastAPI

from forge_app import limits
from tests.integration.helpers import register_actor

pytestmark = [pytest.mark.anyio, pytest.mark.integration]


async def test_exports_share_a_per_user_budget_and_say_when_to_retry(app: FastAPI) -> None:
    ada = await register_actor(app, "Ada")
    bob = await register_actor(app, "Bob")
    ws = f"/api/v1/w/{ada.workspace_id}"
    project = (await ada.client.post(f"{ws}/projects", json={"name": "Shop"})).json()
    base = f"{ws}/projects/{project['id']}"
    budget = limits.exports_by_user.limit

    for n in range(budget):
        url = f"{base}/report/export" if n % 2 else f"{base}/export"
        assert (await ada.client.get(url, params={"format": "xlsx"})).status_code == 200

    limited = await ada.client.get(f"{base}/report/export", params={"format": "xlsx"})
    assert limited.status_code == 429
    assert limited.json()["error"]["code"] == "rate_limited"
    assert 1 <= int(limited.headers["retry-after"]) <= 60
    bob_ws = f"/api/v1/w/{bob.workspace_id}"
    other = (await bob.client.post(f"{bob_ws}/projects", json={"name": "Mine"})).json()
    bob_export = await bob.client.get(f"{bob_ws}/projects/{other['id']}/export")
    assert bob_export.status_code == 200


async def test_assistant_messages_are_limited_per_user(app: FastAPI) -> None:
    ada = await register_actor(app, "Ada")
    ws = f"/api/v1/w/{ada.workspace_id}"
    conversation = (await ada.client.post(f"{ws}/conversations")).json()
    url = f"{ws}/conversations/{conversation['id']}/messages"
    for _ in range(limits.model_calls_by_user.limit):
        assert (await ada.client.post(url, json={"text": "hello"})).status_code == 201

    assert (await ada.client.post(url, json={"text": "hello"})).status_code == 429
