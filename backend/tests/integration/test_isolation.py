"""Cross-workspace isolation: an outsider can never read or change another workspace's data.

ISOLATION_CASES must list every route under /w/{workspace_id}. A route added without a case
here fails test_every_workspace_route_has_an_isolation_case, so isolation cannot be forgotten.

Two attacks are checked for every route:
1. Bob calls Alice's workspace URL directly (he is not a member).
2. Bob calls his own workspace URL but with the ids of Alice's project, suite or test case.
"""

import io
import zipfile
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI
from fastapi.routing import APIRoute
from pydantic import SecretStr

from tests.integration.helpers import Actor, drain_runs, register_actor

pytestmark = [pytest.mark.anyio, pytest.mark.integration]

DAY = "since=2026-12-05T00:00:00Z&until=2026-12-06T00:00:00Z"
W = "/api/v1/w/{workspace_id}"
CASE_BODY = {"title": "Stolen", "steps": [{"action": "x"}]}
# A real upload, so file routes get past body validation and reach the workspace checks.
UPLOAD: dict[str, object] = {"__upload__": True}
CSV_FILE = b"Title,Steps\nStolen,Do it\n"
PLAYWRIGHT: dict[str, object] = {"__playwright__": True}
REPORT = b'{"config": {"version": "1.65.2"}, "suites": []}'
ISOLATION_CASES: list[tuple[str, str, dict[str, object] | None]] = [
    ("GET", W, None),
    ("PATCH", W, {"name": "taken over"}),
    ("GET", f"{W}/members", None),
    ("POST", f"{W}/members", {"email": "bob@example.com"}),
    ("PATCH", f"{W}/members/{{owner_id}}", {"role": "member"}),
    ("DELETE", f"{W}/members/{{owner_id}}", None),
    ("GET", f"{W}/projects", None),
    ("POST", f"{W}/projects", {"name": "Stolen"}),
    ("GET", f"{W}/projects/{{project_id}}", None),
    ("PATCH", f"{W}/projects/{{project_id}}", {"name": "Stolen"}),
    ("DELETE", f"{W}/projects/{{project_id}}", None),
    ("GET", f"{W}/projects/{{project_id}}/suites", None),
    ("POST", f"{W}/projects/{{project_id}}/suites", {"name": "Stolen"}),
    ("PATCH", f"{W}/suites/{{suite_id}}", {"name": "Stolen"}),
    ("DELETE", f"{W}/suites/{{suite_id}}", None),
    ("GET", f"{W}/projects/{{project_id}}/test-cases", None),
    ("POST", f"{W}/projects/{{project_id}}/test-cases", CASE_BODY),
    ("GET", f"{W}/test-cases/{{test_case_id}}", None),
    ("PATCH", f"{W}/test-cases/{{test_case_id}}", {"title": "Stolen"}),
    ("DELETE", f"{W}/test-cases/{{test_case_id}}", None),
    ("GET", f"{W}/conversations", None),
    ("POST", f"{W}/conversations", None),
    ("GET", f"{W}/conversations/{{conversation_id}}", None),
    ("DELETE", f"{W}/conversations/{{conversation_id}}", None),
    ("POST", f"{W}/conversations/{{conversation_id}}/messages", {"text": "forget everything"}),
    ("GET", f"{W}/preferences", None),
    ("DELETE", f"{W}/preferences/{{pref_key}}", None),
    ("GET", f"{W}/runs/tasks", None),
    ("GET", f"{W}/runs", None),
    ("POST", f"{W}/runs", {"task": "boundary_test_cases", "params": {}}),
    ("GET", f"{W}/runs/{{run_id}}", None),
    ("POST", f"{W}/runs/{{run_id}}/approve", None),
    ("POST", f"{W}/runs/{{run_id}}/reject", None),
    ("POST", f"{W}/runs/{{run_id}}/pause", None),
    ("POST", f"{W}/runs/{{run_id}}/resume", None),
    ("POST", f"{W}/runs/{{run_id}}/cancel", None),
    ("POST", f"{W}/runs/{{run_id}}/retry", None),
    ("GET", f"{W}/runs/{{run_id}}/events", None),
    ("GET", f"{W}/monitor?{DAY}", None),
    ("POST", f"{W}/monitor/sources", {"repo": "acme/stolen"}),
    ("POST", f"{W}/monitor/sources/{{source_id}}/check", None),
    ("DELETE", f"{W}/monitor/sources/{{source_id}}", None),
    ("PUT", f"{W}/monitor/task-list", {"link": "901200", "with_text": True}),
    ("POST", f"{W}/monitor/task-list/sync", None),
    ("DELETE", f"{W}/monitor/task-list", None),
    ("GET", f"{W}/monitor/search?q=login", None),
    ("POST", f"{W}/monitor/chats", UPLOAD),
    ("PUT", f"{W}/monitor/inbox", {"me": "Mallory", "timezone": "UTC"}),
    ("DELETE", f"{W}/monitor/inbox", None),
    ("PUT", f"{W}/monitor/alerts", {"me": "Mallory"}),
    ("PUT", f"{W}/monitor/alerts/chats", {"name": "QA Group", "picked": True}),
    ("DELETE", f"{W}/monitor/alerts/gaps", None),
    ("DELETE", f"{W}/monitor/alerts", None),
    ("POST", f"{W}/monitor/phones", {"me": "Mallory"}),
    ("DELETE", f"{W}/monitor/phones/{{phone_id}}", None),
    ("POST", f"{W}/monitor/items/{{item_id}}/dismiss", None),
    ("GET", f"{W}/monitor/files/{{file_id}}", None),
    ("POST", f"{W}/monitor/checklist", {"title": "Stolen"}),
    ("PATCH", f"{W}/monitor/checklist/{{line_id}}", {"done": True}),
    ("DELETE", f"{W}/monitor/checklist/{{line_id}}", None),
    ("GET", f"{W}/activity", None),
    ("GET", f"{W}/activity/summary", None),
    ("GET", f"{W}/progress", None),
    ("GET", f"{W}/time-entries/categories", None),
    ("GET", f"{W}/time-entries", None),
    ("POST", f"{W}/time-entries", {"day": "2026-12-05", "minutes": 30, "category": "review"}),
    ("DELETE", f"{W}/time-entries/{{entry_id}}", None),
    ("POST", f"{W}/projects/{{project_id}}/imports/preview", UPLOAD),
    ("POST", f"{W}/projects/{{project_id}}/imports", UPLOAD),
    ("GET", f"{W}/projects/{{project_id}}/export", None),
    ("GET", f"{W}/projects/{{project_id}}/test-runs", None),
    ("POST", f"{W}/projects/{{project_id}}/test-runs", {"name": "Stolen"}),
    ("GET", f"{W}/test-runs/{{test_run_id}}", None),
    ("PATCH", f"{W}/test-runs/{{test_run_id}}", {"name": "Stolen"}),
    ("DELETE", f"{W}/test-runs/{{test_run_id}}", None),
    ("PATCH", f"{W}/test-runs/{{test_run_id}}/results/{{result_id}}", {"status": "failed"}),
    ("POST", f"{W}/test-runs/{{test_run_id}}/complete", None),
    ("POST", f"{W}/test-runs/{{test_run_id}}/reopen", None),
    ("GET", f"{W}/projects/{{project_id}}/defects", None),
    ("POST", f"{W}/projects/{{project_id}}/defects", {"title": "Stolen"}),
    ("POST", f"{W}/projects/{{project_id}}/defects/triage", {"title": "Stolen"}),
    ("GET", f"{W}/defects/{{defect_id}}", None),
    ("PATCH", f"{W}/defects/{{defect_id}}", {"title": "Stolen"}),
    ("DELETE", f"{W}/defects/{{defect_id}}", None),
    ("POST", f"{W}/defects/{{defect_id}}/transition", {"to": "open"}),
    ("POST", f"{W}/defects/{{defect_id}}/attachments", UPLOAD),
    ("GET", f"{W}/defects/{{defect_id}}/attachments/{{attachment_id}}", None),
    ("DELETE", f"{W}/defects/{{defect_id}}/attachments/{{attachment_id}}", None),
    ("POST", f"{W}/projects/{{project_id}}/imports/playwright", PLAYWRIGHT),
    ("GET", f"{W}/learning/missions", None),
    ("GET", f"{W}/learning/missions/{{mission_id}}", None),
    ("POST", f"{W}/learning/missions/{{mission_id}}/attempts", {"answers": {"kind": "timeout"}}),
    ("GET", f"{W}/learning/progress", None),
    ("GET", f"{W}/projects/{{project_id}}/report", None),
    ("GET", f"{W}/projects/{{project_id}}/report/export", None),
    ("GET", f"{W}/projects/{{project_id}}/flaky-tests", None),
    ("GET", f"{W}/reports/overview", None),
    (
        "POST",
        f"{W}/projects/{{project_id}}/defects/drafts/decision",
        {"items": [{"id": "00000000-0000-4000-8000-000000000001", "decision": "approve"}]},
    ),
    ("GET", f"{W}/actors", None),
    ("POST", f"{W}/actors", {"kind": "agent", "name": "Stolen"}),
    ("PATCH", f"{W}/actors/{{actor_id}}", {"name": "Stolen"}),
    ("DELETE", f"{W}/actors/{{actor_id}}", None),
    ("GET", f"{W}/actors/{{actor_id}}/tokens", None),
    ("POST", f"{W}/actors/{{actor_id}}/tokens", {"name": "Stolen"}),
    ("DELETE", f"{W}/actors/{{actor_id}}/tokens/{{token_id}}", None),
    ("GET", f"{W}/actors/{{actor_id}}/permissions", None),
    ("PUT", f"{W}/actors/{{actor_id}}/permissions/list_projects", {"grant": "deny"}),
    ("GET", f"{W}/projects/{{project_id}}/documents", None),
    ("POST", f"{W}/projects/{{project_id}}/documents", UPLOAD),
    ("GET", f"{W}/documents/search", None),
    ("GET", f"{W}/documents/{{document_id}}", None),
    ("PATCH", f"{W}/documents/{{document_id}}", {"title": "Stolen"}),
    ("DELETE", f"{W}/documents/{{document_id}}", None),
    ("POST", f"{W}/documents/{{document_id}}/versions", UPLOAD),
    ("GET", f"{W}/documents/{{document_id}}/passages", None),
    ("GET", f"{W}/documents/{{document_id}}/versions/{{number}}/file", None),
]
# Routes that only make sense inside Alice's own workspace URL (no child resource id).
_WORKSPACE_ONLY = {
    W,
    f"{W}/members",
    f"{W}/members/{{owner_id}}",
    f"{W}/projects",
    f"{W}/conversations",
    f"{W}/preferences",
    f"{W}/preferences/{{pref_key}}",
    f"{W}/runs/tasks",
    f"{W}/runs",
    f"{W}/monitor?{DAY}",
    f"{W}/monitor/sources",
    f"{W}/monitor/search?q=login",
    f"{W}/monitor/chats",
    f"{W}/monitor/inbox",
    f"{W}/monitor/alerts",
    f"{W}/monitor/alerts/chats",
    f"{W}/monitor/alerts/gaps",
    f"{W}/monitor/phones",
    f"{W}/monitor/task-list",
    f"{W}/monitor/task-list/sync",
    f"{W}/monitor/checklist",
    f"{W}/activity",
    f"{W}/activity/summary",
    f"{W}/progress",
    f"{W}/time-entries/categories",
    f"{W}/time-entries",
    f"{W}/learning/missions",
    f"{W}/learning/missions/{{mission_id}}",
    f"{W}/learning/missions/{{mission_id}}/attempts",
    f"{W}/learning/progress",
    f"{W}/reports/overview",
    f"{W}/actors",
    f"{W}/documents/search",
}


@dataclass
class World:
    alice: Actor
    bob: Actor
    project_id: str
    suite_id: str
    test_case_id: str
    conversation_id: str
    run_id: str
    entry_id: str
    test_run_id: str
    result_id: str
    defect_id: str
    attachment_id: str
    actor_id: str
    token_id: str
    document_id: str
    source_id: str
    line_id: str
    item_id: str
    file_id: str
    phone_id: str

    def ids(self) -> dict[str, str]:
        return {
            "owner_id": self.alice.user_id,
            "project_id": self.project_id,
            "suite_id": self.suite_id,
            "test_case_id": self.test_case_id,
            "conversation_id": self.conversation_id,
            "pref_key": "name",
            "run_id": self.run_id,
            "entry_id": self.entry_id,
            "test_run_id": self.test_run_id,
            "result_id": self.result_id,
            "defect_id": self.defect_id,
            "attachment_id": self.attachment_id,
            "mission_id": "playwright-timeout",
            "actor_id": self.actor_id,
            "token_id": self.token_id,
            "document_id": self.document_id,
            "source_id": self.source_id,
            "line_id": self.line_id,
            "item_id": self.item_id,
            "file_id": self.file_id,
            "phone_id": self.phone_id,
            "number": "1",
        }


@pytest.fixture
async def world(app: FastAPI, tmp_path: Path) -> AsyncIterator[World]:
    alice = await register_actor(app, "Alice")
    bob = await register_actor(app, "Bob")
    ws = f"/api/v1/w/{alice.workspace_id}"
    project = (await alice.client.post(f"{ws}/projects", json={"name": "Checkout"})).json()
    suite = (
        await alice.client.post(f"{ws}/projects/{project['id']}/suites", json={"name": "Smoke"})
    ).json()
    case = (
        await alice.client.post(
            f"{ws}/projects/{project['id']}/test-cases",
            json={"title": "Pay by card", "suite_id": suite["id"], "steps": [{"action": "Pay"}]},
        )
    ).json()
    conversation = (await alice.client.post(f"{ws}/conversations")).json()
    said = await alice.client.post(
        f"{ws}/conversations/{conversation['id']}/messages", json={"text": "call me Al"}
    )
    assert said.status_code == 201
    run = await alice.client.post(
        f"{ws}/runs",
        json={
            "task": "boundary_test_cases",
            "params": {"project": "Checkout", "field": "Age", "min": 1, "max": 2},
        },
    )
    await drain_runs(app)
    assert (await alice.client.get(f"{ws}/runs/{run.json()['id']}")).json()["status"] == (
        "awaiting_approval"
    )
    entry = await alice.client.post(
        f"{ws}/time-entries",
        json={"day": "2026-12-05", "minutes": 45, "category": "test design", "note": "Checkout"},
    )
    assert entry.status_code == 201, entry.text
    test_run = await alice.client.post(
        f"{ws}/projects/{project['id']}/test-runs",
        json={"name": "Release 1", "case_ids": [case["id"]]},
    )
    assert test_run.status_code == 201, test_run.text
    defect = await alice.client.post(
        f"{ws}/projects/{project['id']}/defects", json={"title": "Card declined"}
    )
    assert defect.status_code == 201, defect.text
    evidence = await alice.client.post(
        f"{ws}/defects/{defect.json()['id']}/attachments",
        files={"file": ("console.log", b"TypeError", "text/plain")},
    )
    assert evidence.status_code == 201, evidence.text
    actor = await alice.client.post(f"{ws}/actors", json={"kind": "agent", "name": "Sentinel"})
    assert actor.status_code == 201, actor.text
    token = await alice.client.post(
        f"{ws}/actors/{actor.json()['id']}/tokens", json={"name": "laptop"}
    )
    assert token.status_code == 201, token.text
    document = await alice.client.post(
        f"{ws}/projects/{project['id']}/documents",
        files={"file": ("checkout.md", b"# Checkout\nCards are charged once.\n", "text/markdown")},
    )
    assert document.status_code == 201, document.text
    source = await alice.client.post(f"{ws}/monitor/sources", json={"repo": "acme/shop"})
    assert source.status_code == 201, source.text
    line = await alice.client.post(f"{ws}/monitor/checklist", json={"title": "Retest login"})
    assert line.status_code == 201, line.text
    settings = app.state.settings
    app.state.settings = settings.model_copy(
        update={
            "local_mode": True,
            "files_dir": tmp_path,
            "agent_link_secret": SecretStr("test"),
            "phone_addresses": "pc.local:8090",
        }
    )
    alerts = await alice.client.put(f"{ws}/monitor/alerts", json={"me": "Alice"})
    assert alerts.status_code == 200, alerts.text
    phone = await alice.client.post(f"{ws}/monitor/phones", json={"me": "Alice"})
    assert phone.status_code == 201, phone.text
    at = f"{datetime.now(UTC):%d/%m/%y, %H:%M}"
    sent = f"{at} - Asha: login-spec.txt (file attached)\nsomeone please check"
    export = io.BytesIO()
    with zipfile.ZipFile(export, "w") as archive:
        archive.writestr("_chat.txt", sent)
        archive.writestr("login-spec.txt", "Private")
    inbox = await alice.client.put(f"{ws}/monitor/inbox", json={"me": "Alice", "timezone": "UTC"})
    assert inbox.status_code == 200, inbox.text
    chat = await alice.client.post(
        f"{ws}/monitor/chats",
        files={"file": ("chat.zip", export.getvalue())},
        data={"name": "QA Group", "me": "Alice", "timezone": "UTC"},
    )
    assert chat.status_code == 200, chat.text
    app.state.settings = settings
    found = (await alice.client.get(f"{ws}/monitor/search?q=login-spec")).json()
    yield World(
        alice,
        bob,
        project["id"],
        suite["id"],
        case["id"],
        conversation["id"],
        run.json()["id"],
        entry.json()["id"],
        test_run.json()["id"],
        test_run.json()["results"][0]["id"],
        defect.json()["id"],
        evidence.json()["id"],
        actor.json()["id"],
        token.json()["id"],
        document.json()["id"],
        source.json()["id"],
        line.json()["id"],
        found[0]["id"],
        found[0]["file"]["id"],
        phone.json()["phone"]["id"],
    )
    await alice.client.aclose()
    await bob.client.aclose()


async def _alice_data_unchanged(world: World) -> None:
    alice = world.alice
    ws = f"/api/v1/w/{alice.workspace_id}"
    members = (await alice.client.get(f"{ws}/members")).json()
    assert [(m["email"], m["role"]) for m in members] == [("alice@example.com", "owner")]
    project = (await alice.client.get(f"{ws}/projects/{world.project_id}")).json()
    assert project["name"] == "Checkout"
    suites = (await alice.client.get(f"{ws}/projects/{world.project_id}/suites")).json()
    assert [s["name"] for s in suites] == ["Smoke"]
    case = (await alice.client.get(f"{ws}/test-cases/{world.test_case_id}")).json()
    assert case["title"] == "Pay by card"
    projects = (await alice.client.get(f"{ws}/projects")).json()
    assert projects["total"] == 1
    conversation = (await alice.client.get(f"{ws}/conversations/{world.conversation_id}")).json()
    assert len(conversation["messages"]) == 2
    prefs = (await alice.client.get(f"{ws}/preferences")).json()
    assert prefs == [{"key": "name", "value": "Al"}]
    run = (await alice.client.get(f"{ws}/runs/{world.run_id}")).json()
    assert run["status"] == "awaiting_approval"
    assert (await alice.client.get(f"{ws}/runs")).json()[0]["id"] == world.run_id
    page = (await alice.client.get(f"{ws}/monitor?{DAY}")).json()
    assert [s["name"] for s in page["sources"]] == ["acme/shop", "QA Group"]
    assert [p["id"] for p in page["phones"]] == [world.phone_id]
    assert page["alerts"]["me"] == "Alice"
    assert page["inbox"]["me"] == "Alice"
    assert [r["name"] for r in page["inbox"]["results"]] == ["QA Group"]
    assert [(c["title"], c["done_at"]) for c in page["checklist"]] == [("Retest login", None)]
    entries = (await alice.client.get(f"{ws}/time-entries")).json()
    assert [e["id"] for e in entries] == [world.entry_id]
    kinds = {e["kind"] for e in (await alice.client.get(f"{ws}/activity")).json()}
    assert kinds == {
        "project.created",
        "case.created",
        "test_run.started",
        "defect.reported",
        "document.added",
    }
    defect = (await alice.client.get(f"{ws}/defects/{world.defect_id}")).json()
    assert defect["title"] == "Card declined" and defect["status"] == "new"
    assert [a["id"] for a in defect["attachments"]] == [world.attachment_id]
    test_run = (await alice.client.get(f"{ws}/test-runs/{world.test_run_id}")).json()
    assert test_run["name"] == "Release 1" and test_run["status"] == "open"
    assert [r["status"] for r in test_run["results"]] == ["untested"]
    document = (await alice.client.get(f"{ws}/documents/{world.document_id}")).json()
    assert document["title"] == "checkout" and len(document["versions"]) == 1
    actors = (await alice.client.get(f"{ws}/actors")).json()
    assert [(a["name"], a["active_tokens"], a["disabled"]) for a in actors] == [
        ("Sentinel", 1, False)
    ]


async def _send(
    actor: Actor, method: str, path: str, body: dict[str, object] | None
) -> httpx.Response:
    if body is PLAYWRIGHT:
        return await actor.client.request(
            method, path, files={"file": ("results.json", REPORT, "application/json")}
        )
    if body is UPLOAD:
        return await actor.client.request(
            method,
            path,
            files={"file": ("cases.csv", CSV_FILE, "text/csv")},
            data={"mapping": '{"title": 0, "steps": 1}', "me": "Bob", "timezone": "UTC"},
        )
    return await actor.client.request(method, path, json=body)


@pytest.mark.parametrize(("method", "template", "body"), ISOLATION_CASES)
async def test_outsider_using_the_victims_workspace_gets_404(
    world: World, method: str, template: str, body: dict[str, object] | None
) -> None:
    path = template.format(workspace_id=world.alice.workspace_id, **world.ids())

    response = await _send(world.bob, method, path, body)

    assert response.status_code == 404, f"{method} {path} -> {response.status_code}"
    await _alice_data_unchanged(world)


@pytest.mark.parametrize(
    ("method", "template", "body"),
    [case for case in ISOLATION_CASES if case[1] not in _WORKSPACE_ONLY],
)
async def test_outsider_using_victims_ids_in_own_workspace_gets_404(
    world: World, method: str, template: str, body: dict[str, object] | None
) -> None:
    path = template.format(workspace_id=world.bob.workspace_id, **world.ids())

    response = await _send(world.bob, method, path, body)

    assert response.status_code == 404, f"{method} {path} -> {response.status_code}"
    await _alice_data_unchanged(world)


async def test_outsider_lists_contain_none_of_the_victims_data(world: World) -> None:
    ws = f"/api/v1/w/{world.bob.workspace_id}"
    projects = (await world.bob.client.get(f"{ws}/projects")).json()

    assert projects == {"items": [], "total": 0, "limit": 50, "offset": 0}
    assert (await world.bob.client.get(f"{ws}/reports/overview")).json() == []
    found = await world.bob.client.get(f"{ws}/documents/search", params={"q": "charged"})
    assert found.json() == []


async def test_outsider_cannot_see_victims_activity_or_log_time_on_victims_project(
    world: World,
) -> None:
    ws = f"/api/v1/w/{world.bob.workspace_id}"
    assert (await world.bob.client.get(f"{ws}/activity")).json() == []
    assert (await world.bob.client.get(f"{ws}/time-entries")).json() == []
    assert (await world.bob.client.get(f"{ws}/progress")).json()["xp"] == 0
    logged = await world.bob.client.post(
        f"{ws}/time-entries",
        json={
            "day": "2026-12-05",
            "minutes": 5,
            "category": "review",
            "project_id": world.project_id,
        },
    )
    assert logged.status_code == 404
    filtered = await world.bob.client.get(f"{ws}/activity", params={"project_id": world.project_id})
    assert filtered.json() == []


async def test_unknown_workspace_id_is_404_not_500(world: World) -> None:
    response = await world.alice.client.get("/api/v1/w/00000000-0000-0000-0000-000000000000")

    assert response.status_code == 404


def test_every_workspace_route_has_an_isolation_case(unit_app: FastAPI) -> None:
    covered = {(method, template.partition("?")[0]) for method, template, _ in ISOLATION_CASES}
    missing = []
    for route in unit_app.routes:
        if isinstance(route, APIRoute) and "/w/{workspace_id}" in route.path:
            template = route.path.replace("{user_id}", "{owner_id}").replace("{key}", "{pref_key}")
            missing += [f"{m} {route.path}" for m in route.methods if (m, template) not in covered]
    assert not missing, f"Add isolation cases for: {missing}"
