"""The QA chat: the tester's model asks for a tool, the paired forge-agent runs it.

The model is faked with httpx.MockTransport; the agent side is driven through its HTTP API."""

import io
import json

import httpx
import pytest
from fastapi import FastAPI
from openpyxl import load_workbook

from forge_core.providers.service import ProviderSettings
from forge_core.secrets import SecretBox, generate_key
from tests.integration.helpers import register_actor
from tests.integration.test_providers import fake_dns

pytestmark = [pytest.mark.anyio, pytest.mark.integration]

REPLY = 'Opening it.\n```forge\n{"tool": "open_website", "url": "example.com"}\n```'


def use_model(app: FastAPI, seen: list[dict[str, object]]) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        seen.append(body)
        return httpx.Response(
            200,
            json={
                "model": body["model"],
                "choices": [{"message": {"content": REPLY}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 10, "completion_tokens": 5},
            },
        )

    app.state.provider_settings = ProviderSettings(
        box=SecretBox.from_config(generate_key()),
        allow_private=True,
        client_factory=lambda: httpx.AsyncClient(transport=httpx.MockTransport(handler)),
        resolver=fake_dns,
    )


async def test_chat_asks_for_a_browser_and_the_agent_runs_the_job(app: FastAPI) -> None:
    seen: list[dict[str, object]] = []
    use_model(app, seen)
    ada = await register_actor(app, "Ada")
    ws = f"/api/v1/w/{ada.workspace_id}"
    made = await ada.client.post(
        f"{ws}/providers",
        json={
            "kind": "openai",
            "label": "GPT",
            "model": "gpt-test",
            "api_key": "sk-x" * 5,
            "is_default": True,
        },
    )
    assert made.status_code == 201, made.text

    # Not connected yet: the model is told so, and the reply says the agent is offline.
    first = await ada.client.post(
        f"{ws}/chat", json={"messages": [{"role": "user", "content": "hi"}]}
    )
    assert first.status_code == 200, first.text
    assert first.json()["error"] == "agent_offline"
    assert "NOT connected" in str(seen[-1]["messages"])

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

    reply = (
        await ada.client.post(f"{ws}/chat", json={"messages": [{"role": "user", "content": "go"}]})
    ).json()
    assert reply["tool"] == "open_website"
    assert reply["args"] == {"url": "https://example.com"}
    assert [c["id"] for c in reply["choices"]] == ["chrome", "msedge"]
    assert "Google Chrome" in str(seen[-1]["messages"])

    job = await ada.client.post(
        f"{ws}/agent/jobs",
        json={"tool": "open_website", "args": {**reply["args"], "target": "chrome"}},
    )
    assert job.status_code == 201, job.text
    job_id = job.json()["id"]
    polled = (await agent.get("/next", params={"wait": 0})).json()
    assert polled["job"]["id"] == job_id
    assert polled["args"]["target"] == "chrome"
    done = await agent.post(f"/jobs/{job_id}", json={"ok": True, "result": {"title": "Example"}})
    assert done.status_code == 204
    read = (await ada.client.get(f"{ws}/agent/jobs/{job_id}")).json()
    assert read["status"] == "done"
    assert read["result"] == {"title": "Example"}
    assert (await agent.get("/next", params={"wait": 0})).json()["job"] is None

    refused = await ada.client.post(f"{ws}/agent/jobs", json={"tool": "rm_rf", "args": {}})
    assert refused.status_code == 422
    await agent.aclose()


async def test_excel_and_document_text(app: FastAPI) -> None:
    ada = await register_actor(app, "Ada")
    ws = f"/api/v1/w/{ada.workspace_id}"
    made = await ada.client.post(
        f"{ws}/chat/excel",
        json={
            "filename": "cases",
            "sheets": [
                {
                    "name": "Login",
                    "columns": ["ID", "Title"],
                    "rows": [["TC-1", "=cmd"], ["TC-2", "Valid login"]],
                }
            ],
        },
    )
    assert made.status_code == 200, made.text
    assert 'filename="cases.xlsx"' in made.headers["content-disposition"]
    sheet = load_workbook(io.BytesIO(made.content))["Login"]
    assert [c.value for c in sheet[2]] == ["TC-1", "'=cmd"]

    dupes = await ada.client.post(
        f"{ws}/chat/excel", json={"sheets": [{"name": "A"}, {"name": "A"}, {"name": "A"}]}
    )
    assert load_workbook(io.BytesIO(dupes.content)).sheetnames == ["A", "A_2", "A_3"]

    text = await ada.client.post(
        f"{ws}/chat/extract", files={"file": ("req.csv", b"id,need\n1,login works\n", "text/csv")}
    )
    assert text.status_code == 200, text.text
    assert "login works" in text.json()["text"]
