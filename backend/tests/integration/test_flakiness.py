"""Flaky test detection through the API against real Postgres (ADR 0029)."""

import pytest
from fastapi import FastAPI

from tests.integration.helpers import register_actor
from tests.integration.test_reports import _run
from tests.unit.test_playwright_import import real

pytestmark = [pytest.mark.anyio, pytest.mark.integration]


async def test_flaky_tests_combine_manual_history_and_playwright_retries(app: FastAPI) -> None:
    ada = await register_actor(app, "Ada")
    ws = f"/api/v1/w/{ada.workspace_id}"
    project = (await ada.client.post(f"{ws}/projects", json={"name": "Checkout"})).json()
    base = f"{ws}/projects/{project['id']}"
    steps = [{"action": "Do it", "expected": "It works"}]
    login = (
        await ada.client.post(
            f"{base}/test-cases", json={"title": "Login", "status": "ready", "steps": steps}
        )
    ).json()
    for title in ("Pay", "Refund"):
        made = await ada.client.post(
            f"{base}/test-cases", json={"title": title, "status": "ready", "steps": steps}
        )
        assert made.status_code == 201
    upload = {"file": ("results.json", real(), "application/json")}
    imported = await ada.client.post(
        f"{base}/imports/playwright", files=upload, data={"build_label": "1.4.2"}
    )
    assert imported.status_code == 201, imported.text
    for i, login_outcome in enumerate(["passed", "failed", "passed", "failed"]):
        await _run(
            ada.client,
            ws,
            base,
            f"R{i + 1}",
            {"Login": login_outcome, "Pay": "passed", "Refund": "failed"},
        )

    response = await ada.client.get(f"{base}/flaky-tests")

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["rules"] == {
        "window": 30,
        "min_executions": 3,
        "flaky_score": 40,
        "suspect_score": 15,
    }
    # Login, Pay, Refund + 7 Playwright tests in 2 browsers that passed or failed (12 rows; the
    # 2 skipped are left out) = 3 + 12.
    assert body["analysed"] == 15
    assert body["counts"] == {
        "flaky": 3,
        "suspect": 0,
        "failing": 1,
        "stable": 1,
        "insufficient": 10,
    }
    findings = body["findings"]
    assert [(f["title"], f["browser"], f["verdict"]) for f in findings] == [
        ("Checkout > shows a receipt (flaky)", "desktop", "flaky"),
        ("Checkout > shows a receipt (flaky)", "mobile", "flaky"),
        ("Login", "", "flaky"),
        ("Refund", "", "failing"),
    ]
    first = findings[2]  # same score as the receipt rows; ties sort by title
    assert first["test_case_id"] == login["id"]
    assert (first["score"], first["confidence"], first["transitions"]) == (100, "low", 3)
    assert first["signals"] == {"retry": 0.0, "same_build": 0.0, "flip": 1.0}
    assert first["reasons"] == ["Outcome changed 3 times in 4 runs."]
    assert first["recommendation"]["action"] == "investigate"  # 4 runs: low confidence
    assert [p["outcome"] for p in first["timeline"]] == ["passed", "failed", "passed", "failed"]
    assert [p["run_name"] for p in first["timeline"]] == ["R1", "R2", "R3", "R4"]
    receipt = findings[0]
    assert receipt["retried_passes"] == 1 and receipt["timeline"][0]["build"] == "1.4.2"
    assert receipt["timeline"][0]["outcome"] == "retried"
    assert receipt["recommendation"]["action"] == "investigate"  # one run is not enough
    assert any("passes when retried" in h for h in receipt["hints"])
    assert findings[3]["recommendation"]["action"] == "fix"


async def test_a_project_without_runs_has_nothing_to_report(app: FastAPI) -> None:
    ada = await register_actor(app, "Ada")
    ws = f"/api/v1/w/{ada.workspace_id}"
    project = (await ada.client.post(f"{ws}/projects", json={"name": "Empty"})).json()

    body = (await ada.client.get(f"{ws}/projects/{project['id']}/flaky-tests")).json()

    assert body["analysed"] == 0 and body["findings"] == []
    missing = await ada.client.get(
        f"{ws}/projects/00000000-0000-4000-8000-000000000000/flaky-tests"
    )
    assert missing.status_code == 404
