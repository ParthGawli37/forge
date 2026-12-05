"""Import and export through the API against real Postgres."""

import io
import json
from typing import Any

import pytest
from docx import Document
from fastapi import FastAPI
from openpyxl import Workbook, load_workbook

from tests.integration.helpers import Actor, register_actor

pytestmark = [pytest.mark.anyio, pytest.mark.integration]


def workbook(rows: list[list[object]]) -> bytes:
    book = Workbook()
    sheet = book.active
    assert sheet is not None
    for row in rows:
        sheet.append(row)
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


SHEET = workbook(
    [
        ["ID", "Test Case Title", "Module", "Steps", "Expected Result", "Priority", "Status"],
        ["TC-1", "Pay by card", "Payments", "1. Add item\n2. Pay", "2. Receipt shown", "High",
         "Ready"],
        ["TC-2", "Refund", "payments", "Ask for refund", "Refund issued", "P3", "Draft"],
        ["TC-3", "Apply coupon", "Promotions", "Enter code", "", "Medium", "Passed"],
    ]
)  # fmt: skip
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


async def _setup(app: FastAPI) -> tuple[Actor, str]:
    ada = await register_actor(app, "Ada")
    ws = f"/api/v1/w/{ada.workspace_id}"
    project = (await ada.client.post(f"{ws}/projects", json={"name": "Checkout"})).json()
    await ada.client.post(f"{ws}/projects/{project['id']}/suites", json={"name": "Payments"})
    return ada, f"{ws}/projects/{project['id']}"


def _upload(
    data: bytes, name: str = "cases.xlsx", mapping: dict[str, object] | None = None
) -> dict[str, Any]:
    form = {"mapping": json.dumps(mapping)} if mapping is not None else {}
    return {"files": {"file": (name, data, XLSX)}, "data": form}


async def test_preview_then_import_creates_cases_and_suites(app: FastAPI) -> None:
    ada, base = await _setup(app)
    preview = await ada.client.post(f"{base}/imports/preview", **_upload(SHEET))
    assert preview.status_code == 200, preview.text
    body = preview.json()
    assert body["mapping"] == {
        "title": 1, "preconditions": None, "steps": 3, "expected": 4,
        "priority": 5, "status": 6, "suite": 2,
    }  # fmt: skip
    assert body["total_cases"] == 3 and body["total_steps"] == 4 and body["can_import"]
    assert body["existing_suites"] == ["Payments"] and body["new_suites"] == ["Promotions"]
    assert body["cases"][0]["steps"][1] == {"action": "Pay", "expected": "Receipt shown"}
    assert [i["message"] for i in body["issues"]] == [
        "Status 'Passed' isn't known; saved as draft."
    ]
    # nothing is saved by a preview
    assert (await ada.client.get(f"{base}/test-cases")).json()["total"] == 0

    done = await ada.client.post(f"{base}/imports", **_upload(SHEET, mapping=body["mapping"]))
    assert done.status_code == 201, done.text
    assert done.json() == {"created": 3, "suites_created": 1}
    cases = (await ada.client.get(f"{base}/test-cases")).json()["items"]
    by_title = {c["title"]: c for c in cases}
    assert by_title["Pay by card"]["status"] == "ready"
    assert by_title["Refund"]["priority"] == "low"
    suites = (await ada.client.get(f"{base}/suites")).json()
    assert sorted(s["name"] for s in suites) == ["Payments", "Promotions"]
    assert by_title["Refund"]["suite_id"] == next(
        s["id"] for s in suites if s["name"] == "Payments"
    )

    ws = base.split("/projects/")[0]
    events = (await ada.client.get(f"{ws}/activity")).json()
    assert events[0]["kind"] == "cases.imported" and events[0]["xp"] == 0
    assert "3 test case(s) from cases.xlsx" in events[0]["title"]


async def test_a_custom_mapping_and_a_blocking_row_import_nothing(app: FastAPI) -> None:
    ada, base = await _setup(app)
    data = b"Name,What to do\nLogin,Open the page\n,Orphan step\n"
    bad = await ada.client.post(
        f"{base}/imports", **_upload(b"What to do\n,Orphan\n", "c.csv", {"title": None})
    )
    assert bad.status_code == 422
    custom = {"title": 0, "steps": 1}
    preview = (
        await ada.client.post(f"{base}/imports/preview", **_upload(data, "c.csv", custom))
    ).json()
    assert preview["total_cases"] == 1
    assert preview["cases"][0]["steps"] == [
        {"action": "Open the page", "expected": ""},
        {"action": "Orphan step", "expected": ""},
    ]
    orphan = b"Title,Steps\n,Lost step\nLogin,Open\n"
    refused = await ada.client.post(f"{base}/imports", **_upload(orphan, "c.csv", custom))
    assert refused.status_code == 422
    assert "Nothing was imported. Row 2" in refused.json()["error"]["message"]
    assert (await ada.client.get(f"{base}/test-cases")).json()["total"] == 0


async def test_unsafe_and_invalid_uploads_are_refused(app: FastAPI) -> None:
    ada, base = await _setup(app)
    macro = await ada.client.post(f"{base}/imports/preview", **_upload(b"PK..", "evil.xlsm"))
    assert macro.status_code == 422 and "Macro" in macro.json()["error"]["message"]
    big = await ada.client.post(
        f"{base}/imports/preview", **_upload(b"a" * (5 * 1024 * 1024 + 10), "big.csv")
    )
    assert big.status_code == 422
    junk = await ada.client.post(
        f"{base}/imports/preview",
        **_upload(b"Title\nx\n", "c.csv", None) | {"data": {"mapping": "{"}},
    )
    assert junk.status_code == 422
    weird = await ada.client.post(
        f"{base}/imports/preview", files={"file": ("c.csv", b"Title\nx\n")}, data={"mapping": "[1]"}
    )
    assert weird.status_code == 422


async def test_exports_in_every_format(app: FastAPI) -> None:
    ada, base = await _setup(app)
    mapping = {"title": 1, "steps": 3, "expected": 4, "status": 6, "suite": 2, "priority": 5}
    await ada.client.post(f"{base}/imports", **_upload(SHEET, mapping=mapping))

    xlsx = await ada.client.get(f"{base}/export", params={"format": "xlsx"})
    assert xlsx.status_code == 200
    assert xlsx.headers["content-type"] == XLSX
    disposition = xlsx.headers["content-disposition"]
    assert disposition.startswith('attachment; filename="Checkout-test-cases-')
    assert disposition.endswith('.xlsx"')
    sheet = load_workbook(io.BytesIO(xlsx.content)).active
    assert sheet is not None
    assert [c.value for c in sheet[1]][:2] == ["Title", "Suite"]
    assert sheet.max_row == 4

    ready = await ada.client.get(f"{base}/export", params={"format": "csv", "status": "ready"})
    text = ready.content.decode("utf-8-sig")
    assert "Pay by card" in text and "Refund" not in text

    docx = await ada.client.get(f"{base}/export", params={"format": "docx"})
    assert "Checkout: test cases" in Document(io.BytesIO(docx.content)).paragraphs[0].text

    pdf = await ada.client.get(f"{base}/export", params={"format": "pdf", "tz": "Asia/Kolkata"})
    assert pdf.content.startswith(b"%PDF-")
    assert pdf.headers["cache-control"] == "no-store"

    assert (await ada.client.get(f"{base}/export", params={"format": "exe"})).status_code == 422
