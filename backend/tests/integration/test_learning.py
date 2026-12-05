"""Learning Lab through the API: grading, best attempt, one-off XP and skills, per user."""

import pytest
from fastapi import FastAPI

from tests.integration.helpers import register_actor
from tests.unit.test_learning import MODEL_ANSWERS

pytestmark = [pytest.mark.anyio, pytest.mark.integration]


async def test_attempts_are_graded_and_xp_is_paid_once(app: FastAPI) -> None:
    ada = await register_actor(app, "Ada")
    base = f"/api/v1/w/{ada.workspace_id}/learning"
    missions = (await ada.client.get(f"{base}/missions")).json()
    assert len(missions) == 6 and all(
        m["attempts"] == 0 and m["best_score"] is None for m in missions
    )

    weak = await ada.client.post(
        f"{base}/missions/playwright-timeout/attempts",
        json={
            "answers": {"kind": "timeout", "cause": "slow_network", "next_step": "increase_timeout"}
        },
    )
    assert weak.status_code == 201, weak.text
    assert (
        weak.json()["score"] == 30 and not weak.json()["passed"] and weak.json()["xp_awarded"] == 0
    )
    good = (
        await ada.client.post(
            f"{base}/missions/playwright-timeout/attempts",
            json={"answers": MODEL_ANSWERS["playwright-timeout"]},
        )
    ).json()
    again = (
        await ada.client.post(
            f"{base}/missions/playwright-timeout/attempts",
            json={"answers": MODEL_ANSWERS["playwright-timeout"]},
        )
    ).json()
    assert (good["score"], good["passed"], good["xp_awarded"]) == (100, True, 25)
    assert again["xp_awarded"] == 0

    detail = (await ada.client.get(f"{base}/missions/playwright-timeout")).json()
    assert detail["attempts"] == 3 and detail["best_score"] == 100 and detail["passed"]
    assert detail["best_attempt"]["score"] == 100 and detail["article"] == "playwright-basics"
    assert "Timeout 5000ms" in detail["scenario"]
    assert (await ada.client.get(f"/api/v1/w/{ada.workspace_id}/progress")).json()["xp"] == 25

    progress = (await ada.client.get(f"{base}/progress")).json()
    assert (progress["missions_passed"], progress["missions_total"]) == (1, 6)
    playwright = next(s for s in progress["skills"] if s["skill"] == "Automation with Playwright")
    assert playwright == {
        "skill": "Automation with Playwright",
        "level": 100,
        "passed": 1,
        "total": 1,
    }
    kinds = [
        e["kind"] for e in (await ada.client.get(f"/api/v1/w/{ada.workspace_id}/activity")).json()
    ]
    assert kinds.count("learning.passed") == 2 and kinds.count("learning.attempted") == 1


async def test_progress_is_per_user_and_errors_are_plain(app: FastAPI) -> None:
    ada = await register_actor(app, "Ada")
    bob = await register_actor(app, "Bob")
    ws = f"/api/v1/w/{ada.workspace_id}"
    invited = await ada.client.post(f"{ws}/members", json={"email": bob.email})
    assert invited.status_code == 201
    await ada.client.post(
        f"{ws}/learning/missions/partitions-age/attempts",
        json={"answers": MODEL_ANSWERS["partitions-age"]},
    )

    bobs = (await bob.client.get(f"{ws}/learning/missions")).json()
    assert all(m["attempts"] == 0 for m in bobs)
    missing = await ada.client.get(f"{ws}/learning/missions/nope")
    assert missing.status_code == 404
    bad = await ada.client.post(
        f"{ws}/learning/missions/partitions-age/attempts", json={"answers": {"picks": "x"}}
    )
    assert bad.status_code == 422 and "Check your answer" in bad.json()["error"]["message"]
