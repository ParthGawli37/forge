"""Spreadsheet import parsing and file exports (pure, no database)."""

import io
import zipfile
from datetime import UTC, datetime

import pytest
from docx import Document
from openpyxl import Workbook, load_workbook

from testforge import models
from testforge.models import Priority
from testforge.transfer import (
    ExportCase,
    TransferError,
    build_cases,
    export_cases,
    read_table,
    suggest_mapping,
)
from testforge.transfer.mapping import pair_steps, split_lines

NOW = datetime(2026, 12, 5, 12, 0, tzinfo=UTC)


def xlsx(rows: list[list[object]]) -> bytes:
    book = Workbook()
    sheet = book.active
    assert sheet is not None
    for row in rows:
        sheet.append(row)
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def test_csv_with_semicolons_and_bom_is_read() -> None:
    data = b'\xef\xbb\xbfTitle;Steps;Expected Result\nLogin;"1. Open\n2. Sign in";Home page\n'
    table = read_table("cases.CSV", data)
    assert table.headers == ["Title", "Steps", "Expected Result"]
    assert table.rows == [["Login", "1. Open\n2. Sign in", "Home page"]]


def test_windows_encoded_csv_is_read() -> None:
    table = read_table("c.csv", "Title\nCafé menu\n".encode("cp1252"))
    assert table.rows == [["Café menu"]]


def test_xlsx_reads_values_and_pads_rows() -> None:
    table = read_table("c.xlsx", xlsx([[None], ["Title", "Priority"], ["Pay", 1.0], ["Refund"]]))
    assert table.sheet == "Sheet"
    assert table.headers == ["Title", "Priority"]
    assert table.rows == [["Pay", "1"], ["Refund", ""]]


@pytest.mark.parametrize(
    ("name", "message"),
    [
        ("evil.xlsm", "Macro-enabled"),
        ("old.xls", "Old .xls"),
        ("notes.txt", "Upload an Excel workbook"),
    ],
)
def test_other_file_types_are_refused(name: str, message: str) -> None:
    with pytest.raises(TransferError, match=message):
        read_table(name, b"data")


def test_xlsx_with_a_vba_project_is_refused_even_when_renamed() -> None:
    buffer = io.BytesIO(xlsx([["Title"], ["x"]]))
    with zipfile.ZipFile(buffer, "a") as archive:
        archive.writestr("xl/vbaProject.bin", b"\x00" * 10)
    with pytest.raises(TransferError, match="macros"):
        read_table("innocent.xlsx", buffer.getvalue())


def test_zip_bomb_and_garbage_are_refused() -> None:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("xl/workbook.xml", b"<x/>")
        archive.writestr("xl/big.xml", b"0" * (60 * 1024 * 1024))
    assert len(buffer.getvalue()) < 1024 * 1024  # small on the wire
    with pytest.raises(TransferError, match="50 MB"):
        read_table("bomb.xlsx", buffer.getvalue())
    with pytest.raises(TransferError, match=r"valid \.xlsx"):
        read_table("fake.xlsx", b"PK not really a zip")


def test_limits() -> None:
    with pytest.raises(TransferError, match=r"larger than 5 MB"):
        read_table("big.csv", b"a" * (5 * 1024 * 1024 + 1))
    with pytest.raises(TransferError, match="empty"):
        read_table("e.csv", b"")
    rows = "Title\n" + "x\n" * 2001
    with pytest.raises(TransferError, match="2000 rows"):
        read_table("many.csv", rows.encode())
    with pytest.raises(TransferError, match="50 columns"):
        read_table("wide.csv", (",".join(["h"] * 51) + "\n").encode())


def test_mapping_is_guessed_from_common_headers() -> None:
    headers = ["TC ID", "Test Case Title", "Module", "Pre-conditions", "Test Steps",
               "Expected Results", "Priority", "Status"]  # fmt: skip
    assert suggest_mapping(headers) == {
        "title": 1,
        "suite": 2,
        "preconditions": 3,
        "steps": 4,
        "expected": 5,
        "priority": 6,
        "status": 7,
    }


def test_numbered_lines_pair_up_and_a_single_result_goes_to_the_last_step() -> None:
    assert split_lines("1. Open\r\n2) Type\n\n- Submit\nStep 4: Check") == [
        "Open", "Type", "Submit", "Check"
    ]  # fmt: skip
    assert pair_steps("1. Open\n2. Pay", "Receipt shown") == [
        {"action": "Open", "expected": ""},
        {"action": "Pay", "expected": "Receipt shown"},
    ]
    assert pair_steps("Open", "a\nb") == [{"action": "Open", "expected": "a\nb"}]


def test_build_cases_handles_both_layouts_and_reports_issues() -> None:
    table = read_table(
        "c.csv",
        (
            b"Title,Steps,Expected,Priority,Status,Suite\n"
            b'Pay by card,"1. Add item\n2. Pay",2. Receipt,P1,Approved,Checkout\n'
            b",Check email,Email arrives,,,\n"
            b"Refund,Ask,,Whenever,Passed,checkout\n"
            b",,,,,\n"
            b",,,High,,\n"
        ),
    )
    result = build_cases(table, suggest_mapping(table.headers))
    first, second = result.cases
    assert first.title == "Pay by card" and first.priority == Priority.HIGH
    assert first.status == models.TestCaseStatus.READY
    assert [s["action"] for s in first.steps] == ["Add item", "Pay", "Check email"]
    assert first.steps[-1]["expected"] == "Email arrives"
    assert second.priority == Priority.MEDIUM and second.status == models.TestCaseStatus.DRAFT
    assert result.suites == ["Checkout"] and second.suite == "Checkout"
    messages = [(i.row, i.message) for i in result.issues]
    assert (4, "Unknown priority 'Whenever'; using medium.") in messages
    assert (4, "Status 'Passed' isn't known; saved as draft.") in messages
    assert (6, "No title, so this row is skipped.") in messages
    assert not result.blocking


def test_bad_mappings_are_refused() -> None:
    table = read_table("c.csv", b"A,B\nx,y\n")
    with pytest.raises(TransferError, match="title"):
        build_cases(table, {"steps": 1})
    with pytest.raises(TransferError, match="doesn't exist"):
        build_cases(table, {"title": 7})
    with pytest.raises(TransferError, match="one field only"):
        build_cases(table, {"title": 0, "steps": 0})
    with pytest.raises(TransferError, match="Unknown field"):
        build_cases(table, {"title": 0, "owner": 1})
    orphan = read_table("c.csv", b"Title,Steps\n,Do it\n")
    assert build_cases(orphan, {"title": 0, "steps": 1}).blocking


STEPS = [{"action": "Open <cart>", "expected": "Cart & total"}, {"action": "Pay", "expected": ""}]
CASES = [
    ExportCase('=HYPERLINK("http://evil")', "Checkout", "high", "ready", "Logged in", STEPS),
    ExportCase("Refund", "", "low", "draft", "", []),
]


def test_csv_and_xlsx_exports_neutralise_formulas_and_round_trip() -> None:
    csv_bytes = export_cases(CASES, "csv", title="T", generated=NOW)
    assert csv_bytes.startswith("﻿".encode())
    table = read_table("export.csv", csv_bytes)
    assert table.rows[0][0].startswith("'=HYPERLINK")

    xlsx_bytes = export_cases(CASES, "xlsx", title="T", generated=NOW)
    sheet = load_workbook(io.BytesIO(xlsx_bytes)).active
    assert sheet is not None
    assert sheet["A2"].data_type == "s" and str(sheet["A2"].value).startswith("'=")
    again = build_cases(read_table("e.xlsx", xlsx_bytes), suggest_mapping(table.headers))
    assert [c.title for c in again.cases][1] == "Refund"
    assert again.cases[0].steps == [
        {"action": "Open <cart>", "expected": "Cart & total"},
        {"action": "Pay", "expected": ""},
    ]
    assert again.cases[0].suite == "Checkout" and again.cases[0].priority == Priority.HIGH


def test_docx_and_pdf_exports() -> None:
    docx_bytes = export_cases(CASES, "docx", title="Checkout: test cases", generated=NOW)
    doc = Document(io.BytesIO(docx_bytes))
    text = "\n".join(p.text for p in doc.paragraphs)
    assert "Checkout: test cases" in text and "2. Refund" in text
    assert doc.tables[0].rows[1].cells[1].text == "Open <cart>"

    pdf = export_cases(CASES, "pdf", title="Checkout & co", generated=NOW)
    assert pdf.startswith(b"%PDF-") and b"%%EOF" in pdf[-1024:]

    with pytest.raises(TransferError, match="Export as one of"):
        export_cases(CASES, "pptx", title="T", generated=NOW)
