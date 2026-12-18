"""Forge as a connector (ADR 0041): the capability registry over the REST external API and the
MCP server, with allow / ask / deny per actor, workspace isolation and an audit trail."""

import json
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from forge_core.runtime.models import AuditEvent
from tests.integration.helpers import Actor, register_actor
from tests.integration.test_actors import _actor_with_token, _bearer

pytestmark = [pytest.mark.anyio, pytest.mark.integration]

EXT = "/api/ext/v1/capabilities"
MCP = "/api/mcp"
MCP_HEADERS = {"Accept": "application/json, text/event-stream"}


async def _seed(owner: Actor) -> dict[str, str]:
    ws = f"/api/v1/w/{owner.workspace_id}"
    project = (await owner.client.post(f"{ws}/projects", json={"name": "Checkout"})).json()
    base = f"{ws}/projects/{project['id']}"
    case = (
        await owner.client.post(
            f"{base}/test-cases",
            json={
                "title": "Pay by card",
                "status": "ready",
                "steps": [{"action": "Pay", "expected": "Paid"}],
            },
        )
    ).json()
    defect = (
        await owner.client.post(
            f"{base}/defects",
            json={"title": "Coupon breaks total", "severity": "major", "test_case_id": case["id"]},
        )
    ).json()
    return {"project": project["id"], "case": case["id"], "defect": defect["id"]}


async def test_rest_lists_and_calls_read_capabilities(app: FastAPI, db: AsyncSession) -> None:
    alice = await register_actor(app, "Alice")
    ids = await _seed(alice)
    actor_id, _, token = await _actor_with_token(alice)

    async with _bearer(app, token) as claude:
        listed = (await claude.get(EXT)).json()
        assert {c["name"] for c in listed} >= {"list_projects", "get_defect"}
        assert all(c["decision"] == "allow" and c["effect"] == "read" for c in listed)

        projects = (await claude.post(f"{EXT}/list_projects", json={})).json()["result"]
        assert projects == {
            "projects": [{"id": ids["project"], "name": "Checkout", "description": ""}],
            "total": 1,
        }
        project = (
            await claude.post(f"{EXT}/get_project", json={"project_id": ids["project"]})
        ).json()["result"]
        assert project["test_cases"]["ready"] == 1 and project["open_defects"] == 1

        defects = (
            await claude.post(
                f"{EXT}/list_defects",
                json={"project_id": ids["project"], "severity": ["major"], "query": "coupon"},
            )
        ).json()["result"]
        assert [d["key"] for d in defects["defects"]] == ["DEF-1"]
        defect = (await claude.post(f"{EXT}/get_defect", json={"defect_id": ids["defect"]})).json()[
            "result"
        ]
        assert defect["title"] == "Coupon breaks total" and defect["test_case_id"] == ids["case"]
        case = (
            await claude.post(f"{EXT}/get_test_case", json={"test_case_id": ids["case"]})
        ).json()["result"]
        assert case["steps"] == [{"action": "Pay", "expected": "Paid"}]

        bad = await claude.post(f"{EXT}/get_defect", json={"defect_id": "nope"})
        assert bad.status_code == 422 and "must be an id" in bad.text
        unknown = await claude.post(f"{EXT}/drop_tables", json={})
        assert unknown.status_code == 404
        foreign = await claude.post(f"{EXT}/get_defect", json={"defect_id": ids["case"]})
        assert foreign.status_code == 404

    failed = list(
        await db.scalars(
            select(AuditEvent)
            .where(AuditEvent.action == "capability.failed")
            .order_by(AuditEvent.seq)
        )
    )
    assert [(e.details["capability"], e.details["reason"]) for e in failed] == [
        ("get_defect", "invalid"),
        ("drop_tables", "not_found"),
        ("get_defect", "not_found"),
    ]

    events = list(
        await db.scalars(select(AuditEvent).where(AuditEvent.action == "capability.called"))
    )
    assert len(events) == 5
    assert {e.via for e in events} == {"api"}
    assert {str(e.agent_actor_id) for e in events} == {actor_id}
    assert {str(e.actor_id) for e in events} == {alice.user_id}


async def test_an_actor_never_reads_another_workspace(app: FastAPI) -> None:
    alice, bob = await register_actor(app, "Alice"), await register_actor(app, "Bob")
    theirs = await _seed(bob)
    _, _, token = await _actor_with_token(alice)
    async with _bearer(app, token) as claude:
        assert (await claude.post(f"{EXT}/list_projects", json={})).json()["result"]["total"] == 0
        for name, args in [
            ("get_project", {"project_id": theirs["project"]}),
            ("get_defect", {"defect_id": theirs["defect"]}),
            ("get_test_case", {"test_case_id": theirs["case"]}),
            ("list_defects", {"project_id": theirs["project"]}),
            ("list_test_cases", {"project_id": theirs["project"]}),
        ]:
            response = await claude.post(f"{EXT}/{name}", json=args)
            assert response.status_code == 404, name


async def test_owner_permissions_allow_ask_deny(app: FastAPI, db: AsyncSession) -> None:
    alice = await register_actor(app, "Alice")
    await _seed(alice)
    actor_id, _, token = await _actor_with_token(alice)
    url = f"/api/v1/w/{alice.workspace_id}/actors/{actor_id}/permissions"

    listed = (await alice.client.get(url)).json()
    row = next(p for p in listed if p["capability"] == "list_projects")
    assert row == {
        "capability": "list_projects",
        "title": "List projects",
        "effect": "read",
        "default": "allow",
        "grant": None,
        "decision": "allow",
    }

    denied = await alice.client.put(f"{url}/list_projects", json={"grant": "deny"})
    assert denied.json()["decision"] == "deny"
    async with _bearer(app, token) as claude:
        refused = await claude.post(f"{EXT}/list_projects", json={})
        assert refused.status_code == 403
        assert refused.json()["error"]["code"] == "capability_denied"
        assert (
            next(c for c in (await claude.get(EXT)).json() if c["name"] == "list_projects")[
                "decision"
            ]
            == "deny"
        )

        await alice.client.put(f"{url}/list_projects", json={"grant": "ask"})
        ask = await claude.post(f"{EXT}/list_projects", json={})
        assert ask.status_code == 400 and ask.json()["error"]["code"] == "needs_approval"

        cleared = await alice.client.put(f"{url}/list_projects", json={"grant": None})
        assert cleared.json() | {} == row
        assert (await claude.post(f"{EXT}/list_projects", json={})).status_code == 200

    assert (await alice.client.put(f"{url}/nope", json={"grant": "deny"})).status_code == 404
    assert (await alice.client.put(f"{url}/list_projects", json={"grant": "x"})).status_code == 422
    refused_events = list(
        await db.scalars(
            select(AuditEvent)
            .where(AuditEvent.action == "capability.refused")
            .order_by(AuditEvent.seq)
        )
    )
    assert [e.details["reason"] for e in refused_events] == ["capability_denied", "needs_approval"]
    grant_events = list(
        await db.scalars(
            select(AuditEvent)
            .where(AuditEvent.action == "actor.grant_set")
            .order_by(AuditEvent.seq)
        )
    )
    assert [e.details["decision"] for e in grant_events] == ["deny", "ask", None]


async def _rpc(
    client: httpx.AsyncClient,
    method: str,
    params: dict[str, Any],
    version: str = "2025-11-25",
    rid: int = 1,
) -> dict[str, Any]:
    headers = MCP_HEADERS | {"MCP-Protocol-Version": version}
    if version >= "2026-07-28":  # the single-exchange protocol mirrors routing in headers
        headers |= {"Mcp-Method": method} | (
            {"Mcp-Name": params["name"]} if "name" in params else {}
        )
    response = await client.post(
        MCP,
        json={"jsonrpc": "2.0", "id": rid, "method": method, "params": params},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


async def test_mcp_handshake_lists_and_calls_tools(app: FastAPI, db: AsyncSession) -> None:
    alice = await register_actor(app, "Alice")
    ids = await _seed(alice)
    actor_id, _, token = await _actor_with_token(alice)
    await alice.client.put(
        f"/api/v1/w/{alice.workspace_id}/actors/{actor_id}/permissions/list_test_cases",
        json={"grant": "deny"},
    )
    async with _bearer(app, token) as claude:
        init = await _rpc(
            claude,
            "initialize",
            {
                "protocolVersion": "2025-11-25",
                "capabilities": {},
                "clientInfo": {"name": "test", "version": "1"},
            },
        )
        assert init["result"]["serverInfo"]["name"] == "forge"
        assert "tools" in init["result"]["capabilities"]

        tools = (await _rpc(claude, "tools/list", {}, rid=2))["result"]["tools"]
        names = {t["name"] for t in tools}
        assert "get_defect" in names and "list_test_cases" not in names  # denied: hidden
        assert all(t["annotations"]["readOnlyHint"] for t in tools)

        called = (
            await _rpc(
                claude,
                "tools/call",
                {"name": "get_project", "arguments": {"project_id": ids["project"]}},
                rid=3,
            )
        )["result"]
        assert called.get("isError") is not True
        assert called["structuredContent"]["name"] == "Checkout"
        assert json.loads(called["content"][0]["text"])["open_defects"] == 1

        mistake = (
            await _rpc(
                claude, "tools/call", {"name": "get_defect", "arguments": {"defect_id": "x"}}, rid=4
            )
        )["result"]
        assert mistake["isError"] is True and "must be an id" in mistake["content"][0]["text"]

    events = list(
        await db.scalars(select(AuditEvent).where(AuditEvent.via == "mcp").order_by(AuditEvent.seq))
    )
    assert [(e.action, e.details["capability"]) for e in events] == [
        ("capability.called", "get_project"),
        ("capability.failed", "get_defect"),
    ]


async def test_mcp_needs_a_valid_token(app: FastAPI) -> None:
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as anonymous:
        response = await anonymous.post(
            MCP, json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"}, headers=MCP_HEADERS
        )
        assert response.status_code == 401
        assert response.headers["www-authenticate"] == "Bearer"
    async with _bearer(app, "fgt_not-a-real-token") as stranger:
        response = await stranger.post(
            MCP, json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"}, headers=MCP_HEADERS
        )
        assert response.status_code == 401


async def test_mcp_2026_single_exchange_without_handshake(app: FastAPI) -> None:
    alice = await register_actor(app, "Alice")
    await _seed(alice)
    _, _, token = await _actor_with_token(alice)
    meta = {
        "io.modelcontextprotocol/protocolVersion": "2026-07-28",
        "io.modelcontextprotocol/clientInfo": {"name": "test", "version": "1"},
        "io.modelcontextprotocol/clientCapabilities": {},
    }
    async with _bearer(app, token) as claude:
        listed = await _rpc(claude, "tools/list", {"_meta": meta}, version="2026-07-28")
        assert "list_projects" in {t["name"] for t in listed["result"]["tools"]}
        called = await _rpc(
            claude,
            "tools/call",
            {"_meta": meta, "name": "list_projects", "arguments": {}},
            version="2026-07-28",
        )
        assert called["result"]["structuredContent"]["total"] == 1
