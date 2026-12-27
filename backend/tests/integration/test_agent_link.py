"""The forge-agent link: FORGE gives the paired computer a job and reads back the result.

The agent side is driven through its HTTP API."""

import httpx
import pytest
from fastapi import FastAPI

from tests.integration.helpers import register_actor

pytestmark = [pytest.mark.anyio, pytest.mark.integration]


async def test_a_paired_computer_runs_a_job(app: FastAPI) -> None:
    ada = await register_actor(app, "Ada")
    ws = f"/api/v1/w/{ada.workspace_id}"
    job_body = {"tool": "open_website", "args": {"url": "example.com", "target": "chrome"}}

    assert (await ada.client.get(f"{ws}/agent")).json() == {"connected": False, "inventory": {}}
    offline = await ada.client.post(f"{ws}/agent/jobs", json=job_body)
    assert offline.status_code == 422

    token = (await ada.client.get(f"{ws}/agent/token")).json()["token"]
    agent = httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://test/api/v1/agent",
        headers={"Authorization": f"Bearer {token}", "x-forge-csrf": "1"},
    )
    bad = await agent.post("/hello", json={"inventory": {}}, headers={"Authorization": "Bearer x"})
    assert bad.status_code == 401
    inventory = {
        "browsers": [{"id": "chrome", "label": "Google Chrome"}, {"id": "msedge", "label": "Edge"}],
        "devices": [{"id": "127.0.0.1:5555", "label": "BlueStacks", "ready": True}],
    }
    assert (await agent.post("/hello", json={"inventory": inventory})).status_code == 200

    status = (await ada.client.get(f"{ws}/agent")).json()
    assert status == {"connected": True, "inventory": inventory}

    job = await ada.client.post(f"{ws}/agent/jobs", json=job_body)
    assert job.status_code == 201, job.text
    job_id = job.json()["id"]
    polled = (await agent.get("/next", params={"wait": 0})).json()
    assert polled["job"]["id"] == job_id
    assert polled["args"] == {"url": "https://example.com", "target": "chrome"}
    done = await agent.post(f"/jobs/{job_id}", json={"ok": True, "result": {"title": "Example"}})
    assert done.status_code == 204
    read = (await ada.client.get(f"{ws}/agent/jobs/{job_id}")).json()
    assert read["status"] == "done"
    assert read["result"] == {"title": "Example"}
    assert (await agent.get("/next", params={"wait": 0})).json()["job"] is None

    refused = await ada.client.post(f"{ws}/agent/jobs", json={"tool": "rm_rf", "args": {}})
    assert refused.status_code == 422
    await agent.aclose()
