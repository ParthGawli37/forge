"""Reports through the API against real Postgres: counts, trend, defects, flaky, exports."""

import io
import zipfile

import pytest
from fastapi import FastAPI

from tests.integration.helpers import register_actor
from tests.unit.test_playwright_import import real

pytestmark = [pytest.mark.anyio, pytest.mark.integration]


async def _run(client, ws: str, base: str, name: str, outcomes: dict[str, str]) -> None:  # type: ignore[no-untyped-def]
    run = (await client.post(f"{base}/test-runs", json={"name": name})).json()
    for result in run["results"]:
        if result["title"] in outcomes:
            url = f"{ws}/test-runs/{run['id']}/results/{result['id']}"
            response = await client.patch(url, json={"status": outcomes[result["title"]]})
            assert response.status_code == 200, response.text
    assert (await client.post(f"{ws}/test-runs/{run['id']}/complete")).status_code == 200


async def test_project_report_and_overview_reflect_stored_work(app: FastAPI) -> None:
    ada = await register_actor(app, "Ada")
    ws = f"/api/v1/w/{ada.workspace_id}"
    project = (await ada.client.post(f"{ws}/projects", json={"name": "Checkout"})).json()
    empty = (await ada.client.post(f"{ws}/projects", json={"name": "Archive"})).json()
    base = f"{ws}/projects/{project['id']}"
    steps = [{"action": "Pay", "expected": "Receipt"}]
    cases = [
        {"title": "Pay by card", "priority": "critical", "status": "ready", "steps": steps},
        {"title": "Refund", "priority": "low", "status": "ready", "steps": steps},
        {"title": "Coupon", "priority": "high", "status": "ready"},
        {"title": "Idea", "status": "draft"},
        {"title": "Old", "status": "deprecated"},
    ]
    for case in cases:
        assert (await ada.client.post(f"{base}/test-cases", json=case)).status_code == 201
    upload = {"file": ("results.json", real(), "application/json")}
    assert (await ada.client.post(f"{base}/imports/playwright", files=upload)).status_code == 201
    await _run(ada.client, ws, base, "R1", {"Pay by card": "passed", "Refund": "passed"})
    await _run(ada.client, ws, base, "R2", {"Pay by card": "failed", "Refund": "passed"})
    made = await ada.client.post(
        f"{base}/defects", json={"title": "Card declined", "severity": "critical"}
    )
    assert made.status_code == 201, made.text

    report = (await ada.client.get(f"{base}/report", params={"tz": "Asia/Kolkata"})).json()

    assert report["project_name"] == "Checkout"
    cases_m = report["cases"]
    assert (cases_m["active"], cases_m["ready"], cases_m["draft"], cases_m["complete"]) == (
        4,
        3,
        1,
        2,
    )
    assert cases_m["readiness"] == 0.75 and cases_m["never_executed_ready"] == 1
    assert cases_m["by_priority"] == {"critical": 1, "high": 1, "medium": 1, "low": 1}
    assert cases_m["last_results"] == {"failed": 1, "not_run": 2, "passed": 1}
    names = [p["name"] for p in report["trend"]]
    assert names[-2:] == ["R1", "R2"] and len(names) == 3
    assert [p["pass_rate"] for p in report["trend"][-2:]] == [1.0, 0.5]
    assert report["trend"][0]["source"] == "playwright"
    defects = report["defects"]
    assert defects["total"] == 1, "draft defects from the import are not counted"
    assert defects["active_by_severity"]["critical"] == 1
    assert len(defects["weekly"]) == 8 and defects["weekly"][-1]["opened"] == 1
    flaky = [(f["title"], f["browser"], f["score"], f["verdict"]) for f in report["flaky"]]
    assert flaky == [
        ("Checkout > shows a receipt (flaky)", "desktop", 100, "flaky"),
        ("Checkout > shows a receipt (flaky)", "mobile", 100, "flaky"),
    ], "one test that passed on retry, in two browsers"
    texts = [i["text"] for i in report["insights"]]
    assert texts[0] == "1 critical defect(s) still open."
    assert "Pass rate fell from 100% to 50% in the latest run." in texts
    assert "1 ready case(s) have never been run." in texts
    assert (
        "'Checkout > shows a receipt (flaky)' on desktop looks flaky (score 100 of 100)." in texts
    )

    overview = (await ada.client.get(f"{ws}/reports/overview")).json()
    assert [(o["name"], o["active_cases"], o["ready_cases"]) for o in overview] == [
        ("Archive", 0, 0),
        ("Checkout", 4, 3),
    ]
    checkout = overview[1]
    assert (checkout["active_defects"], checkout["critical_defects"]) == (1, 1)
    assert checkout["last_pass_rate"] == 0.5 and checkout["last_run_at"]
    assert checkout["flaky_tests"] == 2 and overview[0]["flaky_tests"] == 0
    assert overview[0]["project_id"] == empty["id"] and overview[0]["last_pass_rate"] is None


async def test_report_exports_carry_the_same_numbers(app: FastAPI) -> None:
    ada = await register_actor(app, "Ada")
    ws = f"/api/v1/w/{ada.workspace_id}"
    project = (await ada.client.post(f"{ws}/projects", json={"name": "=Shop"})).json()
    base = f"{ws}/projects/{project['id']}"
    await ada.client.post(f"{base}/test-cases", json={"title": "Pay", "status": "ready"})

    xlsx = await ada.client.get(f"{base}/report/export", params={"format": "xlsx"})
    pdf = await ada.client.get(f"{base}/report/export", params={"format": "pdf"})
    docx = await ada.client.get(f"{base}/report/export", params={"format": "docx"})

    assert xlsx.status_code == 200 and pdf.status_code == 200 and docx.status_code == 200
    assert 'filename="Shop-report-' in xlsx.headers["content-disposition"]
    assert xlsx.headers["cache-control"] == "no-store"
    assert pdf.content.startswith(b"%PDF")
    from openpyxl import load_workbook

    book = load_workbook(io.BytesIO(xlsx.content))
    assert book.sheetnames[0] == "Summary"
    summary = {row[0]: row[1] for row in book["Summary"].iter_rows(min_row=2, values_only=True)}
    assert summary["Active test cases"] == "1" and summary["Ready"] == "1 (100%)"
    with zipfile.ZipFile(io.BytesIO(docx.content)) as z:
        assert "=Shop: QA report" in z.read("word/document.xml").decode()
    bad = await ada.client.get(f"{base}/report/export", params={"format": "exe"})
    assert bad.status_code == 422
