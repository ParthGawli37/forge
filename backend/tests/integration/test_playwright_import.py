"""Playwright import and draft review against real Postgres, using a real 1.65.2 report."""

import json

import pytest
from fastapi import FastAPI

from tests.integration.helpers import Actor, register_actor
from tests.unit.test_playwright_import import minimal, real

pytestmark = [pytest.mark.anyio, pytest.mark.integration]


async def _project(app: FastAPI) -> tuple[Actor, str, str]:
    ada = await register_actor(app, "Ada")
    ws = f"/api/v1/w/{ada.workspace_id}"
    project = (await ada.client.post(f"{ws}/projects", json={"name": "Checkout"})).json()
    return ada, ws, f"{ws}/projects/{project['id']}"


def _upload(data: bytes, **form: str) -> dict[str, object]:
    return {"files": {"file": ("results.json", data, "application/json")}, "data": form}


async def test_import_creates_completed_run_results_and_drafts(app: FastAPI) -> None:
    ada, ws, base = await _project(app)

    response = await ada.client.post(
        f"{base}/imports/playwright",
        **_upload(real(), run_name="Nightly", environment="staging", build_label="1.4.2"),
    )

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["created"] and body["run_name"] == "Nightly"
    assert body["counts"] == {"total": 14, "passed": 8, "failed": 4, "blocked": 0, "skipped": 2}
    assert (body["flaky"], body["failure_groups"], body["drafts_created"]) == (2, 2, 2)
    run = (await ada.client.get(f"{ws}/test-runs/{body['test_run_id']}")).json()
    assert run["status"] == "completed" and run["source"] == "playwright"
    assert (run["tool_version"], run["build_label"]) == ("1.65.2", "1.4.2")
    failed = [r for r in run["results"] if r["status"] == "failed"]
    assert {r["browser"] for r in failed} == {"desktop", "mobile"}
    assert all(r["location"].startswith("checkout.spec.ts:") and r["note"] for r in failed)
    flaky = [r for r in run["results"] if r["flaky"]]
    assert len(flaky) == 2 and flaky[0]["note"].startswith("Flaky: passed on retry 1")

    drafts = (await ada.client.get(f"{base}/defects", params={"status": "draft"})).json()["items"]
    assert sorted(d["title"] for d in drafts) == [
        "[Assertion] applies a coupon to the total (checkout.spec.ts)",
        "[Timeout] pays with a saved card (checkout.spec.ts)",
    ]
    assert all(d["source"] == "playwright" and d["test_result_id"] for d in drafts)
    active = (await ada.client.get(f"{base}/defects", params={"status": ["new", "open"]})).json()
    assert active["total"] == 0  # drafts are not defects until approved
    kinds = [e["kind"] for e in (await ada.client.get(f"{ws}/activity")).json()]
    assert "test_run.imported" in kinds and "defect.drafted" not in kinds


async def test_same_file_twice_returns_the_first_run(app: FastAPI) -> None:
    ada, _ws, base = await _project(app)
    first = (await ada.client.post(f"{base}/imports/playwright", **_upload(real()))).json()

    again = await ada.client.post(f"{base}/imports/playwright", **_upload(real()))

    assert again.status_code == 200 and not again.json()["created"]
    assert again.json()["test_run_id"] == first["test_run_id"]
    assert again.json()["counts"]["total"] == 14
    runs = (await ada.client.get(f"{base}/test-runs")).json()
    assert len(runs) == 1


async def test_reimport_does_not_redraft_and_suggests_merge_with_open_defect(app: FastAPI) -> None:
    ada, ws, base = await _project(app)
    await ada.client.post(f"{base}/imports/playwright", **_upload(real()))
    drafts = (await ada.client.get(f"{base}/defects", params={"status": "draft"})).json()["items"]
    pay = next(d for d in drafts if "pays" in d["title"])
    coupon = next(d for d in drafts if "coupon" in d["title"])
    decided = await ada.client.post(
        f"{base}/defects/drafts/decision",
        json={"items": [{"id": pay["id"], "decision": "approve"}]},
    )
    assert decided.json() == {"approved": [pay["key"]], "rejected": [], "merged": []}

    # The same failures in a different file (another night): coupon is still a draft, pay is open.
    report = json.loads(real())
    report["stats"]["startTime"] = "2026-12-06T02:00:00.000Z"
    second = await ada.client.post(
        f"{base}/imports/playwright", **_upload(json.dumps(report).encode())
    )

    body = second.json()
    assert body["created"] and body["already_proposed"] == 1 and body["drafts_created"] == 1
    new_drafts = (await ada.client.get(f"{base}/defects", params={"status": "draft"})).json()[
        "items"
    ]
    fresh = next(d for d in new_drafts if d["id"] != coupon["id"])
    assert fresh["duplicate_of_id"] == pay["id"]  # suggested merge into the open defect

    merged = await ada.client.post(
        f"{base}/defects/drafts/decision",
        json={"items": [{"id": fresh["id"], "decision": "merge"}]},
    )
    assert merged.json()["merged"] == [fresh["key"]]
    detail = (await ada.client.get(f"{ws}/defects/{fresh['id']}")).json()
    assert detail["status"] == "rejected" and detail["resolution_note"].startswith(
        f"Merged into {pay['key']}"
    )


async def test_decisions_are_atomic_and_once_only(app: FastAPI) -> None:
    ada, ws, base = await _project(app)
    await ada.client.post(f"{base}/imports/playwright", **_upload(real()))
    drafts = (await ada.client.get(f"{base}/defects", params={"status": "draft"})).json()["items"]
    a, b = drafts
    url = f"{base}/defects/drafts/decision"

    bad_merge = await ada.client.post(
        url,
        json={
            "items": [{"id": a["id"], "decision": "approve"}, {"id": b["id"], "decision": "merge"}]
        },
    )
    assert bad_merge.status_code == 422  # no merge target: nothing changes
    still = (await ada.client.get(f"{base}/defects", params={"status": "draft"})).json()
    assert still["total"] == 2

    ok = await ada.client.post(
        url,
        json={
            "items": [{"id": a["id"], "decision": "approve"}, {"id": b["id"], "decision": "reject"}]
        },
    )
    assert ok.status_code == 200
    twice = await ada.client.post(url, json={"items": [{"id": a["id"], "decision": "reject"}]})
    assert twice.status_code == 409
    dup = await ada.client.post(
        url,
        json={
            "items": [{"id": b["id"], "decision": "reject"}, {"id": b["id"], "decision": "reject"}]
        },
    )
    assert dup.status_code == 422
    rejected = (await ada.client.get(f"{ws}/defects/{b['id']}")).json()
    assert rejected["status"] == "rejected" and rejected["closed_at"]


async def test_bad_reports_and_suite_that_failed_to_start(app: FastAPI) -> None:
    ada, _ws, base = await _project(app)

    bad = await ada.client.post(f"{base}/imports/playwright", **_upload(b'{"suites": []}'))
    assert bad.status_code == 422 and "Playwright JSON report" in bad.json()["error"]["message"]
    assert (await ada.client.get(f"{base}/test-runs")).json() == []

    broken = minimal(errors=[{"message": "Error: Cannot find module '@playwright/test'"}])
    started = (await ada.client.post(f"{base}/imports/playwright", **_upload(broken))).json()
    assert started["counts"]["total"] == 0 and started["drafts_created"] == 1
    drafts = (await ada.client.get(f"{base}/defects", params={"status": "draft"})).json()["items"]
    assert drafts[0]["title"] == "[Error] The test suite failed to start"


async def test_imports_are_rate_limited_per_user(app: FastAPI) -> None:
    ada, _ws, base = await _project(app)
    for i in range(10):
        body = minimal(stats={"startTime": f"2026-12-05T0{i}:00:00Z"})
        assert (
            await ada.client.post(f"{base}/imports/playwright", **_upload(body))
        ).status_code == 201
    limited = await ada.client.post(f"{base}/imports/playwright", **_upload(minimal(x=1)))
    assert limited.status_code == 429


async def test_xunit_import_makes_a_run_and_java_drafts(app: FastAPI) -> None:
    from tests.unit.test_xunit_import import fixture, zipped

    ada, ws, base = await _project(app)
    data = zipped("TEST-com.shop.CheckoutTest.xml", "robot-output.xml")
    response = await ada.client.post(
        f"{base}/imports/xunit",
        files={"file": ("results.zip", data, "application/zip")},
        data={"run_name": "Regression"},
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["counts"] == {"total": 8, "passed": 3, "failed": 3, "blocked": 0, "skipped": 2}
    assert (body["flaky"], body["failure_groups"], body["drafts_created"]) == (1, 3, 3)
    run = (await ada.client.get(f"{ws}/test-runs/{body['test_run_id']}")).json()
    assert run["source"] == "xunit"
    drafts = (await ada.client.get(f"{base}/defects", params={"status": "draft"})).json()["items"]
    assert all(d["source"] == "xunit" for d in drafts)
    robot = next(d for d in drafts if "Wrong Password" in d["title"])
    detail = (await ada.client.get(f"{ws}/defects/{robot['id']}")).json()
    assert detail["steps_to_reproduce"].startswith('Run: robot --test "Wrong Password')
    assert detail["priority"] == "high"  # tagged critical

    single = await ada.client.post(
        f"{base}/imports/xunit",
        files={"file": ("testng-results.xml", fixture("testng-results.xml"), "text/xml")},
    )
    assert single.status_code == 201 and single.json()["run_name"] == "TestNG run"
    run = (await ada.client.get(f"{ws}/test-runs/{single.json()['test_run_id']}")).json()
    assert run["source"] == "testng"

    bad = await ada.client.post(
        f"{base}/imports/xunit", files={"file": ("x.xml", b"<html/>", "text/xml")}
    )
    assert bad.status_code == 422 and "isn't a result file" in bad.text
