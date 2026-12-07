"""QA activity tracking against real Postgres: automatic timeline, one-off XP, time entries,
summaries and the progress endpoint."""

from datetime import UTC, datetime, timedelta

import pytest
from fastapi import FastAPI

from tests.integration.helpers import Actor, drain_runs, register_actor

pytestmark = [pytest.mark.anyio, pytest.mark.integration]

STEP = {"action": "Pay", "expected": "Receipt shown"}


async def _setup(app: FastAPI, name: str = "Ada") -> tuple[Actor, str, str]:
    ada = await register_actor(app, name)
    ws = f"/api/v1/w/{ada.workspace_id}"
    project = (await ada.client.post(f"{ws}/projects", json={"name": "Checkout"})).json()
    return ada, ws, project["id"]


async def test_work_appears_on_the_timeline_and_one_off_xp_is_paid_once(app: FastAPI) -> None:
    ada, ws, project_id = await _setup(app)
    case = (
        await ada.client.post(
            f"{ws}/projects/{project_id}/test-cases",
            json={"title": "Pay by card", "steps": [{"action": "Pay"}]},
        )
    ).json()
    url = f"{ws}/test-cases/{case['id']}"
    assert (await ada.client.patch(url, json={"status": "ready"})).status_code == 200
    await ada.client.patch(url, json={"status": "draft"})
    await ada.client.patch(url, json={"status": "ready", "steps": [STEP]})

    events = (await ada.client.get(f"{ws}/activity")).json()
    kinds = [e["kind"] for e in events]
    assert kinds.count("case.ready") == 1  # flipping back and forth pays once
    assert kinds.count("case.complete") == 1
    assert kinds.count("case.updated") == 3
    assert kinds[-2:] == ["case.created", "project.created"]  # newest first
    assert {e["project_id"] for e in events} == {project_id}
    assert events[0]["user_id"] == ada.user_id

    progress = (await ada.client.get(f"{ws}/progress")).json()
    assert progress["xp"] == 20 + 10 + 30 + 5
    assert progress["level"] == 2 and progress["rank"] == "Bug Spotter"
    assert (progress["level_xp"], progress["next_level_xp"]) == (50, 200)
    assert progress["streak"] == 1
    assert set(progress["earned"]) == {"launch", "first-case"}
    ready5 = next(a for a in progress["achievements"] if a["id"] == "ready-5")
    assert (ready5["current"], ready5["target"], ready5["earned"]) == (1, 5, False)


async def test_completing_a_run_and_approving_earn_xp(app: FastAPI) -> None:
    ada, ws, _ = await _setup(app)
    run = (
        await ada.client.post(
            f"{ws}/runs",
            json={
                "task": "boundary_test_cases",
                "params": {"project": "Checkout", "field": "Qty", "min": 1, "max": 3},
            },
        )
    ).json()
    await drain_runs(app)
    await ada.client.post(f"{ws}/runs/{run['id']}/approve")
    await drain_runs(app)

    kinds = [e["kind"] for e in (await ada.client.get(f"{ws}/activity")).json()]
    assert kinds[:2] == ["run.succeeded", "approval.approved"]
    assert (await ada.client.get(f"{ws}/progress")).json()["xp"] == 20 + 20 + 5


async def test_achievements_follow_the_suite(app: FastAPI) -> None:
    ada, ws, project_id = await _setup(app)
    for n in range(5):
        await ada.client.post(
            f"{ws}/projects/{project_id}/test-cases",
            json={
                "title": f"Case {n}",
                "steps": [STEP],
                "status": "ready",
                "priority": "critical" if n == 0 else "low",
            },
        )
    progress = (await ada.client.get(f"{ws}/progress")).json()
    assert {"ready-5", "proven", "risk-tamer"} <= set(progress["earned"])
    assert progress["stats"]["ready"] == 5
    # 20 project + 5 * (10 created + 30 ready + 5 complete)
    assert progress["xp"] == 20 + 5 * 45


async def test_time_entries_and_summary(app: FastAPI) -> None:
    ada, ws, project_id = await _setup(app)
    today = datetime.now(UTC).date()
    categories = (await ada.client.get(f"{ws}/time-entries/categories")).json()
    assert "exploratory testing" in categories

    made = await ada.client.post(
        f"{ws}/time-entries",
        json={
            "day": today.isoformat(),
            "minutes": 90,
            "category": "exploratory testing",
            "note": "Checkout edge cases",
            "project_id": project_id,
        },
    )
    assert made.status_code == 201, made.text
    yesterday = (today - timedelta(days=1)).isoformat()
    await ada.client.post(
        f"{ws}/time-entries", json={"day": yesterday, "minutes": 30, "category": "learning"}
    )
    bad = await ada.client.post(
        f"{ws}/time-entries", json={"day": yesterday, "minutes": 30, "category": "napping"}
    )
    assert bad.status_code == 422
    too_long = await ada.client.post(
        f"{ws}/time-entries", json={"day": yesterday, "minutes": 2000, "category": "learning"}
    )
    assert too_long.status_code == 422

    summary = (await ada.client.get(f"{ws}/activity/summary", params={"tz": "UTC"})).json()
    assert len(summary["days"]) == 7 and summary["end"] == today.isoformat()
    assert summary["total_minutes"] == 120
    assert summary["days"][-1]["minutes"] == 90
    assert summary["days"][-1]["by_kind"] == {"project.created": 1}
    assert summary["total_xp"] == 20
    by_project = (
        await ada.client.get(f"{ws}/activity/summary", params={"project_id": project_id})
    ).json()
    assert by_project["total_minutes"] == 90

    # yesterday's time log keeps the streak going
    assert (await ada.client.get(f"{ws}/progress")).json()["streak"] == 2

    entries = (await ada.client.get(f"{ws}/time-entries")).json()
    assert [e["minutes"] for e in entries] == [90, 30]
    gone = await ada.client.delete(f"{ws}/time-entries/{entries[0]['id']}")
    assert gone.status_code == 204
    again = await ada.client.delete(f"{ws}/time-entries/{entries[0]['id']}")
    assert again.status_code == 404


async def test_bad_inputs_are_422(app: FastAPI) -> None:
    ada, ws, _ = await _setup(app)
    assert (await ada.client.get(f"{ws}/progress", params={"tz": "Mars/Base"})).status_code == 422
    wide = await ada.client.get(
        f"{ws}/activity/summary", params={"start": "2025-01-01", "end": "2026-12-01"}
    )
    assert wide.status_code == 422
    naive = await ada.client.get(f"{ws}/activity", params={"since": "2026-12-01T10:00:00"})
    assert naive.status_code == 422


async def test_members_see_team_activity_but_only_delete_their_own_time(app: FastAPI) -> None:
    ada, ws, project_id = await _setup(app)
    bo = await register_actor(app, "Bo")
    added = await ada.client.post(f"{ws}/members", json={"email": bo.email})
    assert added.status_code in (200, 201), added.text
    await bo.client.post(f"{ws}/projects/{project_id}/test-cases", json={"title": "By Bo"})
    entry = (
        await ada.client.post(
            f"{ws}/time-entries", json={"day": "2026-12-01", "minutes": 10, "category": "review"}
        )
    ).json()

    mine = (await bo.client.get(f"{ws}/activity", params={"user_id": bo.user_id})).json()
    assert [e["kind"] for e in mine] == ["case.created"]
    team = (await bo.client.get(f"{ws}/activity")).json()
    assert {e["user_id"] for e in team} == {ada.user_id, bo.user_id}
    assert (await bo.client.get(f"{ws}/time-entries")).json() == []
    assert (await bo.client.delete(f"{ws}/time-entries/{entry['id']}")).status_code == 404
    assert (await bo.client.get(f"{ws}/progress")).json()["xp"] == 10
