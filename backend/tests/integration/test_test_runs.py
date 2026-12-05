"""Test runs through the API against real Postgres: snapshot, results, completion."""

import pytest
from fastapi import FastAPI

from tests.integration.helpers import Actor, register_actor

pytestmark = [pytest.mark.anyio, pytest.mark.integration]


async def _project(app: FastAPI) -> tuple[Actor, str, str]:
    ada = await register_actor(app, "Ada")
    ws = f"/api/v1/w/{ada.workspace_id}"
    project = (await ada.client.post(f"{ws}/projects", json={"name": "Checkout"})).json()
    base = f"{ws}/projects/{project['id']}"
    smoke = (await ada.client.post(f"{base}/suites", json={"name": "Smoke"})).json()
    cases = [
        {"title": "Refund", "priority": "low", "status": "ready"},
        {"title": "Pay by card", "priority": "critical", "status": "ready", "suite_id": smoke["id"],
         "steps": [{"action": "Add item", "expected": "Cart shows 1"},
                   {"action": "Pay", "expected": "Receipt shown"}]},
        {"title": "Coupon", "priority": "high", "status": "ready", "suite_id": smoke["id"]},
        {"title": "Draft idea", "status": "draft"},
    ]  # fmt: skip
    for case in cases:
        made = await ada.client.post(f"{base}/test-cases", json=case)
        assert made.status_code == 201, made.text
    return ada, ws, base


async def test_run_holds_ready_cases_in_suite_then_priority_order(app: FastAPI) -> None:
    ada, _ws, base = await _project(app)

    made = await ada.client.post(
        f"{base}/test-runs", json={"name": "Release 1", "environment": "staging"}
    )

    assert made.status_code == 201, made.text
    run = made.json()
    assert run["status"] == "open" and run["environment"] == "staging"
    assert [r["title"] for r in run["results"]] == ["Refund", "Pay by card", "Coupon"]
    assert [r["suite_name"] for r in run["results"]] == ["", "Smoke", "Smoke"]
    assert run["counts"] == {
        "total": 3, "untested": 3, "passed": 0, "failed": 0, "blocked": 0, "skipped": 0,
        "executed": 0, "pass_rate": None,
    }  # fmt: skip
    listed = (await ada.client.get(f"{base}/test-runs")).json()
    assert [(r["name"], r["counts"]["total"]) for r in listed] == [("Release 1", 3)]


async def test_snapshot_survives_case_edits_and_deletes(app: FastAPI) -> None:
    ada, ws, base = await _project(app)
    run = (await ada.client.post(f"{base}/test-runs", json={"name": "R"})).json()
    pay = next(r for r in run["results"] if r["title"] == "Pay by card")

    await ada.client.patch(f"{ws}/test-cases/{pay['test_case_id']}", json={"title": "Renamed"})
    refund = next(r for r in run["results"] if r["title"] == "Refund")
    deleted = await ada.client.delete(f"{ws}/test-cases/{refund['test_case_id']}")
    assert deleted.status_code == 204

    again = (await ada.client.get(f"{ws}/test-runs/{run['id']}")).json()
    titles = {r["title"]: r for r in again["results"]}
    assert "Pay by card" in titles and "Renamed" not in titles
    assert titles["Refund"]["test_case_id"] is None
    assert [s["action"] for s in titles["Pay by card"]["steps"]] == ["Add item", "Pay"]


async def test_recording_results_updates_counts_and_activity(app: FastAPI) -> None:
    ada, ws, base = await _project(app)
    run = (await ada.client.post(f"{base}/test-runs", json={"name": "R"})).json()
    url = f"{ws}/test-runs/{run['id']}/results"
    pay, coupon, refund = (
        next(r for r in run["results"] if r["title"] == t)
        for t in ("Pay by card", "Coupon", "Refund")
    )
    step_ids = [s["id"] for s in pay["steps"]]

    failed = await ada.client.patch(
        f"{url}/{pay['id']}",
        json={"status": "failed", "note": " No receipt ",
              "step_results": {step_ids[0]: "passed", step_ids[1]: "failed"}},
    )  # fmt: skip
    assert failed.status_code == 200, failed.text
    body = failed.json()
    assert body["status"] == "failed" and body["note"] == "No receipt"
    assert body["executed_by"] == ada.user_id and body["executed_at"]
    await ada.client.patch(f"{url}/{coupon['id']}", json={"status": "passed"})
    await ada.client.patch(f"{url}/{refund['id']}", json={"status": "skipped"})

    counts = (await ada.client.get(f"{ws}/test-runs/{run['id']}")).json()["counts"]
    assert (counts["passed"], counts["failed"], counts["skipped"], counts["executed"]) == (
        1,
        1,
        1,
        3,
    )
    assert counts["pass_rate"] == 0.5  # skipped doesn't count

    back = (await ada.client.patch(f"{url}/{coupon['id']}", json={"status": "untested"})).json()
    assert back["executed_by"] is None and back["executed_at"] is None

    kinds = [e["kind"] for e in (await ada.client.get(f"{ws}/activity")).json()]
    assert {"test_run.started", "result.failed", "result.passed", "result.skipped"} <= set(kinds)
    xp = (await ada.client.get(f"{ws}/progress")).json()["xp"]
    # project 20 + 4 cases x 10 + 3 ready x 30 + complete-case bonus 5; executing scores nothing
    assert xp == 20 + 40 + 90 + 5


async def test_step_results_must_name_known_steps_and_outcomes(app: FastAPI) -> None:
    ada, ws, base = await _project(app)
    run = (await ada.client.post(f"{base}/test-runs", json={"name": "R"})).json()
    pay = next(r for r in run["results"] if r["title"] == "Pay by card")
    url = f"{ws}/test-runs/{run['id']}/results/{pay['id']}"

    unknown = await ada.client.patch(
        url, json={"status": "failed", "step_results": {"nope": "failed"}}
    )
    bad = await ada.client.patch(
        url, json={"status": "failed", "step_results": {pay["steps"][0]["id"]: "maybe"}}
    )

    assert unknown.status_code == 422 and bad.status_code == 422


async def test_completed_run_rejects_results_until_reopened(app: FastAPI) -> None:
    ada, ws, base = await _project(app)
    run = (await ada.client.post(f"{base}/test-runs", json={"name": "R"})).json()
    result_url = f"{ws}/test-runs/{run['id']}/results/{run['results'][0]['id']}"
    await ada.client.patch(result_url, json={"status": "blocked"})

    done = await ada.client.post(f"{ws}/test-runs/{run['id']}/complete")
    assert done.status_code == 200 and done.json()["status"] == "completed"
    assert done.json()["completed_at"]
    assert (await ada.client.post(f"{ws}/test-runs/{run['id']}/complete")).status_code == 409
    assert (await ada.client.patch(result_url, json={"status": "passed"})).status_code == 409

    reopened = await ada.client.post(f"{ws}/test-runs/{run['id']}/reopen")
    assert reopened.json()["status"] == "open" and reopened.json()["completed_at"] is None
    assert (await ada.client.patch(result_url, json={"status": "passed"})).status_code == 200
    summary = [e["title"] for e in (await ada.client.get(f"{ws}/activity")).json()]
    assert any(t.startswith("Completed test run R: 0 passed, 0 failed, 1 blocked") for t in summary)


async def test_choosing_cases_and_empty_selection(app: FastAPI) -> None:
    ada, _ws, base = await _project(app)
    cases = (await ada.client.get(f"{base}/test-cases")).json()["items"]
    draft = next(c for c in cases if c["title"] == "Draft idea")

    chosen = await ada.client.post(
        f"{base}/test-runs", json={"name": "R", "case_ids": [draft["id"]]}
    )
    assert [r["title"] for r in chosen.json()["results"]] == ["Draft idea"]

    other = await register_actor(app, "Bob")
    bobs = f"/api/v1/w/{other.workspace_id}"
    bob_project = (await other.client.post(f"{bobs}/projects", json={"name": "Empty"})).json()
    empty = await other.client.post(
        f"{bobs}/projects/{bob_project['id']}/test-runs", json={"name": "R"}
    )
    assert empty.status_code == 422

    stranger = await ada.client.post(
        f"{base}/test-runs",
        json={"name": "R", "case_ids": ["00000000-0000-0000-0000-000000000000"]},
    )
    assert stranger.status_code == 422


async def test_rename_and_delete_run(app: FastAPI) -> None:
    ada, ws, base = await _project(app)
    run = (await ada.client.post(f"{base}/test-runs", json={"name": "R"})).json()

    renamed = await ada.client.patch(f"{ws}/test-runs/{run['id']}", json={"name": "Sprint 4"})
    assert renamed.json()["name"] == "Sprint 4"
    assert (await ada.client.delete(f"{ws}/test-runs/{run['id']}")).status_code == 204
    assert (await ada.client.get(f"{ws}/test-runs/{run['id']}")).status_code == 404
    # deleting the run leaves the cases alone
    assert (await ada.client.get(f"{base}/test-cases")).json()["total"] == 4
