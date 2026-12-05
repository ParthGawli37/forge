"""Agent runtime against real Postgres: plan, stop before writing, approve or reject, audit.

PRD acceptance criterion 6: the agent plans and executes an approved task."""

import pytest
from fastapi import FastAPI

from tests.integration.helpers import Actor, register_actor

pytestmark = [pytest.mark.anyio, pytest.mark.integration]

BOUNDARY = {"project": "Checkout", "field": "Quantity", "min": 1, "max": 10}


async def _setup(app: FastAPI) -> tuple[Actor, str, str]:
    ada = await register_actor(app, "Ada")
    ws = f"/api/v1/w/{ada.workspace_id}"
    project = (await ada.client.post(f"{ws}/projects", json={"name": "Checkout"})).json()
    return ada, ws, project["id"]


async def _cases(ada: Actor, ws: str, project_id: str) -> list[dict[str, object]]:
    page = (await ada.client.get(f"{ws}/projects/{project_id}/test-cases")).json()
    items: list[dict[str, object]] = page["items"]
    return items


async def test_a_run_stops_before_writing_and_finishes_after_approval(app: FastAPI) -> None:
    ada, ws, project_id = await _setup(app)
    tasks = (await ada.client.get(f"{ws}/runs/tasks")).json()
    assert {"boundary_test_cases", "pairwise_test_cases"} <= {t["task"] for t in tasks}

    started = await ada.client.post(
        f"{ws}/runs", json={"task": "boundary_test_cases", "params": BOUNDARY}
    )
    assert started.status_code == 201, started.text
    run = started.json()
    assert run["status"] == "awaiting_approval"
    assert [(s["tool"], s["status"]) for s in run["steps"]] == [
        ("tf.find_project", "succeeded"),
        ("tf.boundary_cases", "succeeded"),
        ("tf.create_draft_cases", "awaiting_approval"),
    ]
    preview = run["approvals"][0]["preview"]
    assert "cases: 6 item(s)" in preview and "Quantity: 0 (just below the minimum)" in preview
    assert await _cases(ada, ws, project_id) == []  # nothing written before approval

    done = (await ada.client.post(f"{ws}/runs/{run['id']}/approve")).json()
    assert done["status"] == "succeeded"
    assert done["steps"][2]["summary"] == "Created 6 draft test cases"
    assert done["approvals"][0]["status"] == "approved"
    assert done["approvals"][0]["decided_by"] == ada.user_id
    cases = await _cases(ada, ws, project_id)
    assert len(cases) == 6 and {c["status"] for c in cases} == {"draft"}
    assert [e["action"] for e in done["audit"]] == [
        "run.started",
        "step.succeeded",
        "step.succeeded",
        "approval.requested",
        "approval.approved",
        "step.succeeded",
        "run.succeeded",
    ]

    again = await ada.client.post(f"{ws}/runs/{run['id']}/approve")
    assert again.status_code == 409  # a second click cannot run the write twice
    assert len(await _cases(ada, ws, project_id)) == 6
    await ada.client.aclose()


async def test_rejecting_skips_the_write(app: FastAPI) -> None:
    ada, ws, project_id = await _setup(app)
    run = (
        await ada.client.post(
            f"{ws}/runs",
            json={
                "task": "pairwise_test_cases",
                "params": {
                    "project": "Checkout",
                    "parameters": {"os": ["win", "mac"], "lang": ["en", "de"]},
                },
            },
        )
    ).json()
    rejected = (await ada.client.post(f"{ws}/runs/{run['id']}/reject")).json()
    assert rejected["status"] == "rejected"
    assert rejected["steps"][2]["status"] == "skipped"
    assert rejected["audit"][-1]["action"] == "run.rejected"
    assert await _cases(ada, ws, project_id) == []
    await ada.client.aclose()


async def test_failures_are_reported_plainly(app: FastAPI) -> None:
    ada, ws, _ = await _setup(app)
    bad = await ada.client.post(
        f"{ws}/runs",
        json={"task": "boundary_test_cases", "params": {**BOUNDARY, "min": 9, "max": 2}},
    )
    assert bad.status_code == 422
    assert bad.json()["error"]["message"] == "The minimum (9) is greater than the maximum (2)."
    assert (await ada.client.get(f"{ws}/runs")).json() == []  # nothing stored for a bad plan

    unknown = await ada.client.post(f"{ws}/runs", json={"task": "launch_rockets", "params": {}})
    assert unknown.status_code == 422

    missing = (
        await ada.client.post(
            f"{ws}/runs",
            json={"task": "boundary_test_cases", "params": {**BOUNDARY, "project": "Nope"}},
        )
    ).json()
    assert missing["status"] == "failed"
    assert missing["error"] == 'There is no project called "Nope" here.'
    assert [s["status"] for s in missing["steps"]] == ["failed", "pending", "pending"]
    await ada.client.aclose()


async def test_only_the_requester_or_an_owner_can_decide(app: FastAPI) -> None:
    ada, ws, _ = await _setup(app)
    bob = await register_actor(app, "Bob")
    assert (await ada.client.post(f"{ws}/members", json={"email": bob.email})).status_code == 201

    adas_run = (
        await ada.client.post(
            f"{ws}/runs", json={"task": "boundary_test_cases", "params": BOUNDARY}
        )
    ).json()
    denied = await bob.client.post(f"{ws}/runs/{adas_run['id']}/approve")
    assert denied.status_code == 403

    bobs_run = (
        await bob.client.post(
            f"{ws}/runs", json={"task": "boundary_test_cases", "params": BOUNDARY}
        )
    ).json()
    by_owner = await ada.client.post(f"{ws}/runs/{bobs_run['id']}/approve")
    assert by_owner.status_code == 200 and by_owner.json()["status"] == "succeeded"
    await ada.client.aclose()
    await bob.client.aclose()


async def test_the_assistant_plans_a_run_that_waits_for_approval(app: FastAPI) -> None:
    ada, ws, project_id = await _setup(app)
    cid = (await ada.client.post(f"{ws}/conversations")).json()["id"]
    said = await ada.client.post(
        f"{ws}/conversations/{cid}/messages",
        json={"text": "Create boundary test cases for Quantity between 1 and 10 in Checkout"},
    )
    reply = said.json()["reply"]
    assert reply["intent"] == "tf_plan_boundary_cases"
    assert "waiting for your approval on the Runs page" in reply["content"]
    listed = (await ada.client.get(f"{ws}/runs")).json()
    assert [(r["task"], r["status"]) for r in listed] == [
        ("boundary_test_cases", "awaiting_approval")
    ]
    assert await _cases(ada, ws, project_id) == []

    nope = await ada.client.post(
        f"{ws}/conversations/{cid}/messages",
        json={"text": "create test cases for Age between 1 and 5 in Atlantis"},
    )
    assert "The run stopped: There is no project called" in nope.json()["reply"]["content"]
    await ada.client.aclose()
