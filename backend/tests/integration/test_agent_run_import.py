"""forge-agent run import (QA2) against real Postgres, using real forge-agent reports."""

import json

import pytest
from fastapi import FastAPI

from tests.integration.helpers import Actor, register_actor
from tests.unit.test_agent_run_import import bundle, failed, passed, png, with_shots

pytestmark = [pytest.mark.anyio, pytest.mark.integration]


async def _project(app: FastAPI) -> tuple[Actor, str, str]:
    ada = await register_actor(app, "Ada")
    ws = f"/api/v1/w/{ada.workspace_id}"
    project = (await ada.client.post(f"{ws}/projects", json={"name": "Society billing"})).json()
    return ada, ws, f"{ws}/projects/{project['id']}"


def _upload(data: bytes, name: str = "forge-runs.zip", **form: str) -> dict[str, object]:
    return {"files": {"file": (name, data, "application/zip")}, "data": form}


async def test_zip_import_creates_run_results_and_a_draft_with_evidence(app: FastAPI) -> None:
    ada, ws, base = await _project(app)
    data = json.loads(failed())
    data["evidence"]["console_errors"] = ["TypeError: bills is undefined"]
    files = with_shots("penalty", json.dumps(data).encode()) | with_shots("bills", passed())

    response = await ada.client.post(
        f"{base}/imports/forge-agent",
        **_upload(bundle(files), run_name="Owner checks", environment="local demo"),
    )

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["created"] and body["run_name"] == "Owner checks"
    assert body["counts"] == {"total": 2, "passed": 1, "failed": 1, "blocked": 0, "skipped": 0}
    assert (body["failure_groups"], body["drafts_created"], body["warnings"]) == (1, 1, [])
    run = (await ada.client.get(f"{ws}/test-runs/{body['test_run_id']}")).json()
    assert run["status"] == "completed" and run["source"] == "forge-agent"
    bad = next(r for r in run["results"] if r["status"] == "failed")
    assert bad["title"] == "Owner sees an overdue penalty" and bad["browser"] == "chrome"
    assert len(bad["steps"]) == 8 and bad["note"].startswith("Step 7 failed")
    outcomes = [bad["step_results"][s["id"]] for s in bad["steps"]]
    assert outcomes == ["passed"] * 6 + ["failed", "blocked"]
    assert bad["attachments"][0]["path"] == "penalty/shots/01-open.png"

    listed = (await ada.client.get(f"{base}/defects", params={"status": "draft"})).json()
    assert listed["total"] == 1
    draft = (await ada.client.get(f"{ws}/defects/{listed['items'][0]['id']}")).json()
    assert draft["title"].startswith("[Assertion] Owner sees an overdue penalty")
    assert draft["source"] == "forge-agent" and draft["test_result_id"] == bad["id"]
    assert draft["environment"] == "local demo"
    kinds = sorted((a["kind"], a["filename"]) for a in draft["attachments"])
    assert kinds == [("image", "07-expect_text.png"), ("log", "page-evidence.log")]
    image = next(a for a in draft["attachments"] if a["kind"] == "image")
    shot = await ada.client.get(f"{ws}/defects/{draft['id']}/attachments/{image['id']}")
    assert shot.status_code == 200 and shot.content == png()
    active = (await ada.client.get(f"{base}/defects", params={"status": ["new", "open"]})).json()
    assert active["total"] == 0  # a draft is not a defect until someone approves it


async def test_reimport_is_idempotent_and_the_same_failure_is_not_redrafted(app: FastAPI) -> None:
    ada, _ws, base = await _project(app)
    first = await ada.client.post(f"{base}/imports/forge-agent", **_upload(failed(), "report.json"))
    assert first.status_code == 201
    assert any("ZIP" in w for w in first.json()["warnings"])

    again = await ada.client.post(f"{base}/imports/forge-agent", **_upload(failed(), "report.json"))
    assert again.status_code == 200 and not again.json()["created"]

    later = json.loads(failed())
    later["started_at"] = "2026-12-09T09:00:00+00:00"
    second = await ada.client.post(
        f"{base}/imports/forge-agent", **_upload(json.dumps(later).encode(), "report.json")
    )
    body = second.json()
    assert body["created"] and body["drafts_created"] == 0 and body["already_proposed"] == 1


async def test_bad_uploads_are_refused_and_other_workspaces_cannot_import(app: FastAPI) -> None:
    ada, _ws, base = await _project(app)
    bad = await ada.client.post(f"{base}/imports/forge-agent", **_upload(b"not json", "x.json"))
    assert bad.status_code == 422 and "valid JSON" in bad.text
    bob = await register_actor(app, "Bob")
    other = await bob.client.post(f"{base}/imports/forge-agent", **_upload(passed(), "r.json"))
    assert other.status_code == 404


async def test_a_waiting_draft_wins_over_the_approved_defect_with_the_same_failure(
    app: FastAPI,
) -> None:
    ada, _ws, base = await _project(app)
    url = f"{base}/imports/forge-agent"

    def night(day: int) -> bytes:
        data = json.loads(failed())
        data["started_at"] = f"2026-12-{day:02d}T09:00:00+00:00"
        return json.dumps(data).encode()

    await ada.client.post(url, **_upload(night(10), "report.json"))
    first = (await ada.client.get(f"{base}/defects", params={"status": "draft"})).json()["items"]
    await ada.client.post(
        f"{base}/defects/drafts/decision",
        json={"items": [{"id": first[0]["id"], "decision": "approve"}]},
    )
    second = (await ada.client.post(url, **_upload(night(11), "report.json"))).json()
    assert second["drafts_created"] == 1  # suggested as a merge into the approved defect

    third = (await ada.client.post(url, **_upload(night(12), "report.json"))).json()
    assert (third["drafts_created"], third["already_proposed"]) == (0, 1)


async def test_oversized_bodies_are_refused_before_parsing(app: FastAPI) -> None:
    ada, _ws, base = await _project(app)
    big = b"x" * (22 * 1024 * 1024)
    response = await ada.client.post(f"{base}/imports/forge-agent", **_upload(big, "big.zip"))
    assert response.status_code == 413 and "larger than" in response.text
