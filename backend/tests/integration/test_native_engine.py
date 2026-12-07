"""PRD acceptance criterion 2: the native FORGE engine works with no external AI API.

Every outbound HTTP connection is made to fail, and no model connection exists. The assistant
must still classify, keep context, retrieve knowledge, reason about test design and plan an
approved agent task, and every reply must be answered by FORGE itself (``answered_by`` empty).
"""

import httpx
import pytest
from fastapi import FastAPI

from tests.integration.helpers import drain_runs, register_actor

pytestmark = [pytest.mark.anyio, pytest.mark.integration]


async def test_assistant_and_agent_work_with_all_outbound_http_blocked(
    app: FastAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    attempts: list[str] = []

    async def no_network(self: httpx.AsyncHTTPTransport, request: httpx.Request) -> httpx.Response:
        attempts.append(str(request.url))
        raise httpx.ConnectError("outbound network blocked by the test", request=request)

    # The test client talks to the app through ASGITransport, which this does not touch.
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", no_network)
    ada = await register_actor(app, "Ada")
    ws = f"/api/v1/w/{ada.workspace_id}"
    assert (await ada.client.get(f"{ws}/providers")).json()["connections"] == []
    project = (await ada.client.post(f"{ws}/projects", json={"name": "Checkout"})).json()
    await ada.client.post(
        f"{ws}/projects/{project['id']}/test-cases", json={"title": "Pay", "status": "ready"}
    )
    cid = (await ada.client.post(f"{ws}/conversations")).json()["id"]

    async def say(text: str) -> dict[str, object]:
        response = await ada.client.post(f"{ws}/conversations/{cid}/messages", json={"text": text})
        assert response.status_code == 201, response.text
        reply: dict[str, object] = response.json()["reply"]
        assert reply["answered_by"] is None, f"{text!r} was answered by {reply['answered_by']}"
        return reply

    knowledge = await say("what is the difference between smoke and sanity testing?")
    assert "Smoke testing vs sanity testing" in str(knowledge["content"])
    boundaries = await say("boundary values between 1 and 100")
    assert boundaries["intent"] == "tf_boundary_values" and "101" in str(boundaries["content"])
    counted = await say("How many test cases does checkout have?")
    assert counted["intent"] == "tf_count_cases"
    in_focus = await say("show me the ready test cases in it")  # context: "it" = Checkout
    assert "Pay" in str(in_focus["content"])

    run = await ada.client.post(
        f"{ws}/runs",
        json={
            "task": "boundary_test_cases",
            "params": {"project": "Checkout", "field": "Quantity", "min": 1, "max": 10},
        },
    )
    await drain_runs(app)
    run_url = f"{ws}/runs/{run.json()['id']}"
    assert (await ada.client.get(run_url)).json()["status"] == "awaiting_approval"
    approved = await ada.client.post(f"{run_url}/approve")
    assert approved.status_code == 200
    await drain_runs(app)
    assert (await ada.client.get(run_url)).json()["status"] == "succeeded"
    cases = (await ada.client.get(f"{ws}/projects/{project['id']}/test-cases")).json()
    assert cases["total"] > 1

    assert attempts == [], f"the engine tried to reach the network: {attempts}"
