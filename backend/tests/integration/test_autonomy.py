"""Autonomy levels enforced by the runtime, not by a prompt (ADR 0033).

A run's autonomy is chosen when it starts, within the workspace's Owner-set cap, and the
policy decides from each step's effect whether it waits for a person."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

import pytest
from fastapi import FastAPI

from forge_app.runtime import build_worker
from forge_core.runtime import Effect, PlannedStep, Planner, ToolEnv, ToolOutput
from testforge.agent import testforge_tools as tf_tools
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


async def test_runs_default_to_supervised_and_cannot_exceed_the_cap(app: FastAPI) -> None:
    ada, ws, _ = await _setup(app)
    run = (
        await ada.client.post(
            f"{ws}/runs", json={"task": "boundary_test_cases", "params": BOUNDARY}
        )
    ).json()
    assert run["autonomy"] == "supervised"
    assert [s["effect"] for s in run["steps"]] == ["read", "read", "write_reversible"]
    assert run["audit"][0]["details"] == {"task": "boundary_test_cases", "autonomy": "supervised"}

    over = await ada.client.post(
        f"{ws}/runs",
        json={"task": "boundary_test_cases", "params": BOUNDARY, "autonomy": "autonomous"},
    )
    assert over.status_code == 403
    assert "allows runs up to supervised" in over.json()["error"]["message"]
    bad = await ada.client.post(
        f"{ws}/runs",
        json={"task": "boundary_test_cases", "params": BOUNDARY, "autonomy": "yolo"},
    )
    assert bad.status_code == 422
    await ada.client.aclose()


async def test_only_an_owner_changes_the_cap(app: FastAPI) -> None:
    ada, ws, _ = await _setup(app)
    bob = await register_actor(app, "Bob")
    await ada.client.post(f"{ws}/members", json={"email": bob.email, "role": "member"})
    denied = await bob.client.patch(ws, json={"max_autonomy": "autonomous"})
    assert denied.status_code == 403

    changed = await ada.client.patch(ws, json={"max_autonomy": "autonomous"})
    assert changed.status_code == 200, changed.text
    assert changed.json() == {
        "id": ada.workspace_id,
        "name": "Ada's workspace",
        "role": "owner",
        "max_autonomy": "autonomous",
    }
    assert (await ada.client.patch(ws, json={"max_autonomy": "reckless"})).status_code == 422
    renamed = (await ada.client.patch(ws, json={"name": "QA"})).json()
    assert renamed["name"] == "QA" and renamed["max_autonomy"] == "autonomous"
    await ada.client.aclose()
    await bob.client.aclose()


async def test_an_autonomous_run_saves_drafts_without_asking_and_says_so(app: FastAPI) -> None:
    ada, ws, project_id = await _setup(app)
    await ada.client.patch(ws, json={"max_autonomy": "autonomous"})
    run = (
        await ada.client.post(
            f"{ws}/runs",
            json={"task": "boundary_test_cases", "params": BOUNDARY, "autonomy": "autonomous"},
        )
    ).json()
    await drain_runs(app)
    done = (await ada.client.get(f"{ws}/runs/{run['id']}")).json()
    assert done["status"] == "succeeded" and done["approvals"] == []
    assert len(await _cases(ada, ws, project_id)) == 6
    auto = [e for e in done["audit"] if e["action"] == "step.auto_approved"]
    assert [e["details"] for e in auto] == [
        {"step": 2, "effect": "write_reversible", "autonomy": "autonomous"}
    ]
    await ada.client.aclose()


async def test_the_assistant_starts_runs_within_the_cap(app: FastAPI) -> None:
    ada, ws, _ = await _setup(app)
    await ada.client.patch(ws, json={"max_autonomy": "assist"})
    cid = (await ada.client.post(f"{ws}/conversations")).json()["id"]
    said = await ada.client.post(
        f"{ws}/conversations/{cid}/messages",
        json={"text": "Create boundary test cases for Quantity between 1 and 10 in Checkout"},
    )
    assert "I've started it in assist mode" in said.json()["reply"]["content"]
    runs = (await ada.client.get(f"{ws}/runs")).json()
    assert [r["autonomy"] for r in runs] == ["assist"]
    await ada.client.aclose()


# A plan with two reversible writes and one final step, to see how each level asks.


@dataclass(frozen=True)
class _Step:
    name: str
    effect: Effect
    description: str = "Test step"

    async def run(self, env: ToolEnv, args: Mapping[str, Any]) -> ToolOutput:
        return ToolOutput(f"Did {args['label']}", {"label": args["label"]})


@dataclass(frozen=True)
class _Mixed:
    task: str = "test_mixed"
    description: str = "Two drafts, then publish"

    def decompose(self, params: Mapping[str, Any]) -> Sequence[PlannedStep]:
        return [
            PlannedStep("test.look", {"label": "look"}),
            PlannedStep("test.draft", {"label": "draft one"}),
            PlannedStep("test.draft", {"label": "draft two"}),
            PlannedStep("test.publish", {"label": "publish"}),
        ]


def _use_mixed(app: FastAPI) -> None:
    tools = [
        _Step("test.look", "read"),
        _Step("test.draft", "write_reversible"),
        _Step("test.publish", "write_final"),
    ]
    planner = Planner([*tf_tools(), *tools], [_Mixed()])
    app.state.planner = planner
    app.state.run_worker = build_worker(app.state, planner)


async def _approvals_needed(ada: Actor, ws: str, app: FastAPI, autonomy: str) -> list[str]:
    """Start the mixed plan and approve until it finishes; return each approval's preview."""
    run_id = (
        await ada.client.post(
            f"{ws}/runs", json={"task": "test_mixed", "params": {}, "autonomy": autonomy}
        )
    ).json()["id"]
    previews: list[str] = []
    for _ in range(10):
        await drain_runs(app)
        run = (await ada.client.get(f"{ws}/runs/{run_id}")).json()
        if run["status"] != "awaiting_approval":
            assert run["status"] == "succeeded", (run["error"], run["steps"])
            assert {s["status"] for s in run["steps"]} == {"succeeded"}
            return previews
        # Approvals in one test transaction share created_at, so list order is not creation
        # order: take the one that is waiting.
        (pending,) = [a for a in run["approvals"] if a["status"] == "pending"]
        previews.append(pending["preview"])
        await ada.client.post(f"{ws}/runs/{run_id}/approve")
    raise AssertionError("the run never finished")


async def test_each_level_asks_as_the_policy_says(app: FastAPI) -> None:
    ada, ws, _ = await _setup(app)
    await ada.client.patch(ws, json={"max_autonomy": "autonomous"})
    _use_mixed(app)

    assist = await _approvals_needed(ada, ws, app, "assist")
    assert len(assist) == 3  # each write on its own

    supervised = await _approvals_needed(ada, ws, app, "supervised")
    assert len(supervised) == 2  # both drafts together, then the final step
    assert supervised[0].startswith("One approval covers these 2 steps:")
    assert "label: draft one" in supervised[0] and "label: draft two" in supervised[0]
    assert "label: publish" not in supervised[0]
    assert "label: publish" in supervised[1]

    autonomous = await _approvals_needed(ada, ws, app, "autonomous")
    assert len(autonomous) == 1 and "label: publish" in autonomous[0]  # final always asks
    await ada.client.aclose()


async def test_rejecting_a_grouped_approval_skips_every_step_it_covered(app: FastAPI) -> None:
    ada, ws, _ = await _setup(app)
    _use_mixed(app)
    run_id = (
        await ada.client.post(f"{ws}/runs", json={"task": "test_mixed", "params": {}})
    ).json()["id"]
    await drain_runs(app)
    waiting = (await ada.client.get(f"{ws}/runs/{run_id}")).json()
    assert [s["status"] for s in waiting["steps"]] == [
        "succeeded",
        "awaiting_approval",
        "awaiting_approval",
        "pending",
    ]
    rejected = (await ada.client.post(f"{ws}/runs/{run_id}/reject")).json()
    assert rejected["status"] == "rejected"
    assert [s["status"] for s in rejected["steps"]][1:] == ["skipped"] * 3
    await ada.client.aclose()
