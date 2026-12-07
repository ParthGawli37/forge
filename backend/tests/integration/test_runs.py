"""Agent runtime against real Postgres: plan, queue, run in the worker, stop before writing,
approve or reject, pause, resume, cancel, retry, recover, audit and live events.

PRD acceptance criterion 6: the agent plans and executes an approved task. The background
worker's task is off in tests; ``drain_runs`` runs it until nothing is queued (ADR 0032)."""

import json
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi import FastAPI
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from forge_app.platform.db import set_workspace
from forge_app.runtime import build_worker
from forge_core.errors import InvalidError
from forge_core.runtime import PlannedStep, Planner, ToolEnv, ToolOutput
from forge_core.runtime.models import AgentRun
from forge_core.runtime.service import MAX_ATTEMPTS
from testforge.agent import SqlTestforgeWriter
from testforge.agent import testforge_tools as tf_tools
from testforge.agent.writer import SERVICE as WRITER
from tests.integration.helpers import Actor, drain_runs, register_actor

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
    queued = started.json()
    assert queued["status"] == "queued"  # planned and stored; nothing ran in the request
    assert {s["status"] for s in queued["steps"]} == {"pending"}

    await drain_runs(app)
    run = (await ada.client.get(f"{ws}/runs/{queued['id']}")).json()
    assert run["status"] == "awaiting_approval"
    assert run["current_activity"] == "Waiting for your approval"
    assert [(s["tool"], s["status"]) for s in run["steps"]] == [
        ("tf.find_project", "succeeded"),
        ("tf.boundary_cases", "succeeded"),
        ("tf.create_draft_cases", "awaiting_approval"),
    ]
    preview = run["approvals"][0]["preview"]
    assert "cases: 6 item(s)" in preview and "Quantity: 0 (just below the minimum)" in preview
    assert await _cases(ada, ws, project_id) == []  # nothing written before approval

    approved = (await ada.client.post(f"{ws}/runs/{run['id']}/approve")).json()
    assert approved["status"] == "queued"
    assert await _cases(ada, ws, project_id) == []  # the worker runs the write, not the request
    await drain_runs(app)
    done = (await ada.client.get(f"{ws}/runs/{run['id']}")).json()
    assert done["status"] == "succeeded" and done["current_activity"] is None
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
    await drain_runs(app)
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
    await drain_runs(app)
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

    started = (
        await ada.client.post(
            f"{ws}/runs",
            json={"task": "boundary_test_cases", "params": {**BOUNDARY, "project": "Nope"}},
        )
    ).json()
    await drain_runs(app)
    missing = (await ada.client.get(f"{ws}/runs/{started['id']}")).json()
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
    await drain_runs(app)
    denied = await bob.client.post(f"{ws}/runs/{adas_run['id']}/approve")
    assert denied.status_code == 403
    assert (await bob.client.post(f"{ws}/runs/{adas_run['id']}/cancel")).status_code == 403

    bobs_run = (
        await bob.client.post(
            f"{ws}/runs", json={"task": "boundary_test_cases", "params": BOUNDARY}
        )
    ).json()
    await drain_runs(app)
    by_owner = await ada.client.post(f"{ws}/runs/{bobs_run['id']}/approve")
    assert by_owner.status_code == 200 and by_owner.json()["status"] == "queued"
    await drain_runs(app)
    bobs = (await bob.client.get(f"{ws}/runs/{bobs_run['id']}")).json()
    assert bobs["status"] == "succeeded"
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
    assert "Follow it on the Runs page" in reply["content"]
    await drain_runs(app)
    listed = (await ada.client.get(f"{ws}/runs")).json()
    assert [(r["task"], r["status"]) for r in listed] == [
        ("boundary_test_cases", "awaiting_approval")
    ]
    assert await _cases(ada, ws, project_id) == []

    nope = await ada.client.post(
        f"{ws}/conversations/{cid}/messages",
        json={"text": "create test cases for Age between 1 and 5 in Atlantis"},
    )
    assert "I've started it" in nope.json()["reply"]["content"]
    await drain_runs(app)
    failed = [r for r in (await ada.client.get(f"{ws}/runs")).json() if r["status"] == "failed"]
    assert [r["error"] for r in failed] == ['There is no project called "Atlantis" here.']
    await ada.client.aclose()


# --- Background execution and control (ADR 0032) ---------------------------------------------


async def _start(ada: Actor, ws: str) -> str:
    started = await ada.client.post(
        f"{ws}/runs", json={"task": "boundary_test_cases", "params": BOUNDARY}
    )
    assert started.status_code == 201, started.text
    run_id: str = started.json()["id"]
    return run_id


async def _set(db: AsyncSession, ada: Actor, run_id: str, **values: object) -> None:
    """Put a run in a state only a live worker produces (claimed, mid-run, crashed)."""
    await set_workspace(db, ada.workspace_id)
    await db.execute(update(AgentRun).where(AgentRun.id == uuid.UUID(run_id)).values(**values))
    await db.commit()


async def test_a_queued_run_can_be_paused_resumed_and_cancelled(app: FastAPI) -> None:
    ada, ws, project_id = await _setup(app)
    run_id = await _start(ada, ws)

    paused = (await ada.client.post(f"{ws}/runs/{run_id}/pause")).json()
    assert paused["status"] == "paused"
    await drain_runs(app)  # a paused run is not claimed
    assert (await ada.client.get(f"{ws}/runs/{run_id}")).json()["status"] == "paused"
    assert (await ada.client.post(f"{ws}/runs/{run_id}/pause")).status_code == 409

    resumed = (await ada.client.post(f"{ws}/runs/{run_id}/resume")).json()
    assert resumed["status"] == "queued"
    await drain_runs(app)
    waiting = (await ada.client.get(f"{ws}/runs/{run_id}")).json()
    assert waiting["status"] == "awaiting_approval"

    cancelled = (await ada.client.post(f"{ws}/runs/{run_id}/cancel")).json()
    assert cancelled["status"] == "cancelled"
    assert cancelled["approvals"][0]["status"] == "withdrawn"
    assert cancelled["steps"][2]["status"] == "skipped"
    assert (await ada.client.post(f"{ws}/runs/{run_id}/approve")).status_code == 409
    assert (await ada.client.post(f"{ws}/runs/{run_id}/cancel")).status_code == 409
    assert (await ada.client.post(f"{ws}/runs/{run_id}/explode")).status_code in (404, 405)
    actions = [e["action"] for e in cancelled["audit"]]
    assert actions[:2] == ["run.started", "run.paused"]
    assert actions[-1] == "run.cancelled" and "run.resumed" in actions
    assert await _cases(ada, ws, project_id) == []
    await ada.client.aclose()


async def test_a_running_run_pauses_or_cancels_between_steps(
    app: FastAPI, db: AsyncSession
) -> None:
    ada, ws, _ = await _setup(app)
    run_id = await _start(ada, ws)
    # As if a worker had claimed it and is between steps.
    await _set(db, ada, run_id, status="running", lease_until=datetime.now(UTC) - timedelta(1))

    asked = (await ada.client.post(f"{ws}/runs/{run_id}/pause")).json()
    assert asked["status"] == "running" and asked["control"] == "pause"
    await drain_runs(app)
    paused = (await ada.client.get(f"{ws}/runs/{run_id}")).json()
    assert paused["status"] == "paused" and paused["control"] is None
    assert [s["status"] for s in paused["steps"]] == ["pending"] * 3  # stopped before any step

    await ada.client.post(f"{ws}/runs/{run_id}/resume")
    await _set(db, ada, run_id, status="running", lease_until=datetime.now(UTC) - timedelta(1))
    asked = (await ada.client.post(f"{ws}/runs/{run_id}/cancel")).json()
    assert asked["control"] == "cancel"
    await drain_runs(app)
    cancelled = (await ada.client.get(f"{ws}/runs/{run_id}")).json()
    assert cancelled["status"] == "cancelled"
    assert "run.cancel_requested" in [e["action"] for e in cancelled["audit"]]
    await ada.client.aclose()


async def test_a_run_whose_worker_died_is_picked_up_again_then_given_up(
    app: FastAPI, db: AsyncSession
) -> None:
    ada, ws, _ = await _setup(app)
    run_id = await _start(ada, ws)
    await _set(db, ada, run_id, status="running", lease_until=datetime.now(UTC) - timedelta(1))
    await drain_runs(app)  # the lease ran out, so another worker finishes the read-only steps
    assert (await ada.client.get(f"{ws}/runs/{run_id}")).json()["status"] == "awaiting_approval"

    crashing = await _start(ada, ws)
    await _set(
        db,
        ada,
        crashing,
        status="running",
        attempts=MAX_ATTEMPTS,
        lease_until=datetime.now(UTC) - timedelta(1),
    )
    await drain_runs(app)
    failed = (await ada.client.get(f"{ws}/runs/{crashing}")).json()
    assert failed["status"] == "failed"
    assert failed["error"] == "The run stopped the worker several times and was given up."
    await ada.client.aclose()


async def test_a_live_lease_is_not_taken_by_another_worker(app: FastAPI, db: AsyncSession) -> None:
    ada, ws, _ = await _setup(app)
    run_id = await _start(ada, ws)
    await _set(db, ada, run_id, status="running", lease_until=datetime.now(UTC) + timedelta(1))
    await drain_runs(app)
    still = (await ada.client.get(f"{ws}/runs/{run_id}")).json()
    assert still["status"] == "running" and still["steps"][0]["status"] == "pending"
    await ada.client.aclose()


async def test_a_failed_run_is_retried_from_the_failed_step(app: FastAPI) -> None:
    ada, ws, _ = await _setup(app)
    started = await ada.client.post(
        f"{ws}/runs", json={"task": "boundary_test_cases", "params": {**BOUNDARY, "project": "X"}}
    )
    run_id = started.json()["id"]
    await drain_runs(app)
    assert (await ada.client.get(f"{ws}/runs/{run_id}")).json()["status"] == "failed"
    assert (await ada.client.post(f"{ws}/runs/{run_id}/resume")).status_code == 409

    await ada.client.post(f"{ws}/projects", json={"name": "X"})  # fix the cause
    retried = (await ada.client.post(f"{ws}/runs/{run_id}/retry")).json()
    assert retried["status"] == "queued" and retried["error"] is None
    await drain_runs(app)
    after = (await ada.client.get(f"{ws}/runs/{run_id}")).json()
    assert after["status"] == "awaiting_approval"
    assert after["audit"][-4]["action"] == "run.retried"
    assert (await ada.client.post(f"{ws}/runs/{run_id}/retry")).status_code == 409
    await ada.client.aclose()


@dataclass(frozen=True)
class _WritesThenFails:
    name: str = "test.writes_then_fails"
    description: str = "Write a draft case, then fail"
    effect: str = "read"  # claims read so it runs without approval; it writes anyway

    async def run(self, env: ToolEnv, args: Mapping[str, Any]) -> ToolOutput:
        writer = env.service(WRITER)
        assert isinstance(writer, SqlTestforgeWriter)
        await writer.create_draft_cases(uuid.UUID(str(args["project_id"])), [{"title": "Half"}])
        raise InvalidError("The disk is full.")


@dataclass(frozen=True)
class _Method:
    task: str = "test_half_write"
    description: str = "Write half and fail"

    def decompose(self, params: Mapping[str, Any]) -> Sequence[PlannedStep]:
        return [PlannedStep("test.writes_then_fails", {"project_id": params["project_id"]})]


async def test_a_failing_step_leaves_none_of_its_writes(app: FastAPI) -> None:
    ada, ws, project_id = await _setup(app)
    planner = Planner([*tf_tools(), _WritesThenFails()], [_Method()])
    app.state.planner = planner
    app.state.run_worker = build_worker(app.state, planner)
    started = await ada.client.post(
        f"{ws}/runs", json={"task": "test_half_write", "params": {"project_id": project_id}}
    )
    await drain_runs(app)
    run = (await ada.client.get(f"{ws}/runs/{started.json()['id']}")).json()
    assert run["status"] == "failed" and run["error"] == "The disk is full."
    assert await _cases(ada, ws, project_id) == []
    await ada.client.aclose()


def _events(body: str) -> list[tuple[str, dict[str, Any]]]:
    out = []
    for block in body.strip().split("\n\n"):
        fields = dict(line.split(": ", 1) for line in block.splitlines())
        out.append((fields["event"], json.loads(fields["data"])))
    return out


async def test_live_events_follow_the_audit_log(app: FastAPI) -> None:
    ada, ws, _ = await _setup(app)
    run_id = await _start(ada, ws)
    await drain_runs(app)

    response = await ada.client.get(f"{ws}/runs/{run_id}/events")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    events = _events(response.text)
    assert [d["action"] for kind, d in events if kind == "audit"] == [
        "run.started",
        "step.succeeded",
        "step.succeeded",
        "approval.requested",
    ]
    assert events[-1] == (
        "run",
        {
            "status": "awaiting_approval",
            "current_activity": "Waiting for your approval",
            "steps_done": 2,
            "steps_total": 3,
        },
    )

    seq = [d["seq"] for kind, d in events if kind == "audit"]
    resumed = await ada.client.get(
        f"{ws}/runs/{run_id}/events", headers={"Last-Event-ID": str(seq[1])}
    )
    assert [d["action"] for kind, d in _events(resumed.text) if kind == "audit"] == [
        "step.succeeded",
        "approval.requested",
    ]
    missing = await ada.client.get(f"{ws}/runs/{uuid.uuid4()}/events")
    assert missing.status_code == 404
    await ada.client.aclose()
