"""Export test cases as .xlsx, .csv, .pdf or .docx (bytes in memory).

The spreadsheet layout is the one ``build_cases`` imports (one row per case, numbered steps and
expected results), so an export can be edited in Excel and imported again.

Spreadsheet cells that start with ``= + - @`` (or a tab or carriage return) get a leading
apostrophe, so a malicious title can't run as a formula when someone opens the file
(CSV/formula injection).
"""

import csv
import io
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime
from xml.sax.saxutils import escape

from testforge.transfer.tables import TransferError

EXPORT_FORMATS = {
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "csv": "text/csv; charset=utf-8",
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}
HEADERS = ["Title", "Suite", "Priority", "Status", "Preconditions", "Steps", "Expected result"]
_FORMULA_START = ("=", "+", "-", "@", "\t", "\r")


@dataclass(frozen=True)
class ExportCase:
    title: str
    suite: str
    priority: str
    status: str
    preconditions: str
    steps: list[dict[str, str]] = field(default_factory=list)


def safe_cell(text: str) -> str:
    return "'" + text if text.startswith(_FORMULA_START) else text


def _numbered(items: Sequence[str]) -> str:
    return "\n".join(f"{n}. {item}" for n, item in enumerate(items, 1) if item)


def _row(case: ExportCase) -> list[str]:
    actions = [s.get("action", "") for s in case.steps]
    expected = [s.get("expected", "") for s in case.steps]
    expected_text = "\n".join(f"{n}. {e}" for n, e in enumerate(expected, 1) if e)
    return [
        case.title,
        case.suite,
        case.priority,
        case.status,
        case.preconditions,
        _numbered(actions),
        expected_text,
    ]


def to_csv(cases: Sequence[ExportCase]) -> bytes:
    out = io.StringIO(newline="")
    writer = csv.writer(out)
    writer.writerow(HEADERS)
    for case in cases:
        writer.writerow([safe_cell(c) for c in _row(case)])
    return ("﻿" + out.getvalue()).encode("utf-8")  # BOM so Excel reads UTF-8


def to_xlsx(cases: Sequence[ExportCase], title: str) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font

    book = Workbook()
    sheet = book.active
    if sheet is None:  # a new workbook always has one sheet
        sheet = book.create_sheet()
    sheet.title = "Test cases"
    sheet.append(HEADERS)
    for cell in sheet[1]:
        cell.font = Font(bold=True)
    for case in cases:
        sheet.append([safe_cell(c) for c in _row(case)])
    for row in sheet.iter_rows(min_row=2):
        for cell in row:
            cell.alignment = Alignment(wrap_text=True, vertical="top")
    for letter, width in zip("ABCDEFG", (40, 18, 10, 12, 30, 50, 50), strict=True):
        sheet.column_dimensions[letter].width = width
    sheet.freeze_panes = "A2"
    book.properties.title = title[:200]
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def to_docx(cases: Sequence[ExportCase], title: str, generated: datetime) -> bytes:
    from docx import Document

    doc = Document()
    doc.core_properties.title = title[:200]
    doc.add_heading(title, level=0)
    doc.add_paragraph(f"{len(cases)} test case(s). Exported {generated:%d %b %Y %H:%M %Z}.")
    for n, case in enumerate(cases, 1):
        doc.add_heading(f"{n}. {case.title}", level=1)
        meta = f"Priority: {case.priority} · Status: {case.status}"
        doc.add_paragraph(meta + (f" · Suite: {case.suite}" if case.suite else ""))
        if case.preconditions:
            doc.add_paragraph(f"Preconditions: {case.preconditions}")
        if case.steps:
            table = doc.add_table(rows=1, cols=3)
            table.style = "Table Grid"
            for cell, text in zip(table.rows[0].cells, ("#", "Action", "Expected"), strict=True):
                cell.text = text
            for i, step in enumerate(case.steps, 1):
                cells = table.add_row().cells
                cells[0].text = str(i)
                cells[1].text = step.get("action", "")
                cells[2].text = step.get("expected", "")
        else:
            doc.add_paragraph("No steps yet.")
    out = io.BytesIO()
    doc.save(out)
    return out.getvalue()


def _p(text: str) -> str:
    """Escape for reportlab's mini-markup and keep line breaks."""
    return escape(text).replace("\n", "<br/>")


def to_pdf(cases: Sequence[ExportCase], title: str, generated: datetime) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import (
        Flowable,
        Paragraph,
        SimpleDocTemplate,
        Spacer,
        Table,
        TableStyle,
    )

    styles = getSampleStyleSheet()
    body = styles["BodyText"]
    out = io.BytesIO()
    doc = SimpleDocTemplate(
        out, pagesize=A4, title=title[:200], leftMargin=18 * mm, rightMargin=18 * mm
    )
    story: list[Flowable] = [
        Paragraph(_p(title), styles["Title"]),
        Paragraph(_p(f"{len(cases)} test case(s). Exported {generated:%d %b %Y %H:%M %Z}."), body),
        Spacer(1, 6 * mm),
    ]
    for n, case in enumerate(cases, 1):
        story.append(Paragraph(_p(f"{n}. {case.title}"), styles["Heading2"]))
        meta = f"Priority: {case.priority} · Status: {case.status}"
        story.append(Paragraph(_p(meta + (f" · Suite: {case.suite}" if case.suite else "")), body))
        if case.preconditions:
            story.append(Paragraph(_p(f"Preconditions: {case.preconditions}"), body))
        if case.steps:
            rows = [["#", "Action", "Expected"]] + [
                [
                    str(i),
                    Paragraph(_p(s.get("action", "")), body),
                    Paragraph(_p(s.get("expected", "")), body),
                ]
                for i, s in enumerate(case.steps, 1)
            ]
            table = Table(rows, colWidths=[10 * mm, 80 * mm, 80 * mm], repeatRows=1)
            table.setStyle(
                TableStyle(
                    [
                        ("GRID", (0, 0), (-1, -1), 0.4, colors.grey),
                        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e8eef7")),
                        ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ]
                )
            )
            story.append(table)
        else:
            story.append(Paragraph("No steps yet.", body))
        story.append(Spacer(1, 4 * mm))
    doc.build(story)
    return out.getvalue()


def export_cases(
    cases: Sequence[ExportCase], fmt: str, *, title: str, generated: datetime
) -> bytes:
    if fmt == "csv":
        return to_csv(cases)
    if fmt == "xlsx":
        return to_xlsx(cases, title)
    if fmt == "docx":
        return to_docx(cases, title, generated)
    if fmt == "pdf":
        return to_pdf(cases, title, generated)
    raise TransferError(f"Export as one of: {', '.join(EXPORT_FORMATS)}.")
