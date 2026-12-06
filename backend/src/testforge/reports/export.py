"""Render a project report as .xlsx, .pdf or .docx.

The report is first turned into format-neutral sections (a heading and a table each), so the
three formats always carry the same numbers. Spreadsheet cells are guarded against formula
injection with the same rule as the test-case export.
"""

import io
from collections.abc import Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING
from xml.sax.saxutils import escape

from testforge.transfer.export import safe_cell

if TYPE_CHECKING:
    from testforge.report_service import ProjectReport

REPORT_FORMATS = {
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}


@dataclass(frozen=True)
class Section:
    heading: str
    rows: list[list[str]]  # first row is the header


def pct(x: float | None) -> str:
    return "n/a" if x is None else f"{round(x * 100)}%"


def _label(value: str) -> str:
    return value.replace("_", " ").capitalize()


def sections(r: "ProjectReport") -> list[Section]:
    c, d = r.cases, r.defects
    summary = [
        ["Measure", "Value"],
        ["Active test cases", str(c.active)],
        ["Ready", f"{c.ready} ({pct(c.readiness)})"],
        ["Complete (steps with expected results)", str(c.complete)],
        ["Ready but never run", str(c.never_executed_ready)],
        ["Test runs in progress", str(r.open_runs)],
        ["Active defects", str(d.active)],
        ["Critical active defects", str(d.active_by_severity.get("critical", 0))],
        [
            "Median days to close",
            "n/a" if d.median_days_to_close is None else str(d.median_days_to_close),
        ],
        ["Reopen rate", f"{pct(d.reopen_rate)} ({d.reopened} of {d.resolved})"],
    ]
    out = [Section("Summary", summary)]
    out.append(
        Section(
            "Findings",
            [["Level", "Finding", "Based on"]]
            + [[i.level, i.text, "; ".join(i.reasons)] for i in r.insights],
        )
    )
    out.append(
        Section(
            "Latest results per case",
            [["Result", "Cases"]] + [[_label(k), str(v)] for k, v in c.last_results.items()],
        )
    )
    out.append(
        Section(
            "Run trend (oldest first)",
            [["Run", "Source", "Finished", "Executed", "Failed", "Pass rate"]]
            + [
                [
                    p.name,
                    p.source,
                    f"{p.finished.astimezone(r.generated_at.tzinfo):%d %b %Y %H:%M}",
                    str(p.executed),
                    str(p.failed),
                    pct(p.pass_rate),
                ]
                for p in r.trend
            ],
        )
    )
    out.append(
        Section(
            "Active defects by severity",
            [["Severity", "Defects"]]
            + [[_label(k), str(v)] for k, v in d.active_by_severity.items()],
        )
    )
    out.append(
        Section(
            "Defects opened and closed per week",
            [["Week starting", "Opened", "Closed"]]
            + [[f"{w.week_start:%d %b %Y}", str(w.opened), str(w.closed)] for w in d.weekly],
        )
    )
    out.append(
        Section(
            "Flaky tests in recent runs",
            [["Test", "Browser", "Flakiness score", "Verdict"]]
            + [[f.title, f.browser, str(f.score), f.verdict] for f in r.flaky],
        )
    )
    return out


def _title(r: "ProjectReport") -> str:
    return f"{r.project.name}: QA report"


def _stamp(r: "ProjectReport") -> str:
    return f"Generated {r.generated_at:%d %b %Y %H:%M %Z} from stored data."


def to_xlsx(r: "ProjectReport", parts: Sequence[Section]) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Font

    book = Workbook()
    first = book.active
    if first is not None:
        book.remove(first)
    for s in parts:
        sheet = book.create_sheet(s.heading[:31].replace("(", "").replace(")", ""))
        for row in s.rows:
            sheet.append([safe_cell(v) for v in row])
        for cell in sheet[1]:
            cell.font = Font(bold=True)
        for col in sheet.columns:
            width = max(len(str(c.value or "")) for c in col)
            sheet.column_dimensions[col[0].column_letter].width = min(max(width + 2, 10), 70)
        sheet.freeze_panes = "A2"
    book.properties.title = _title(r)[:200]
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def to_docx(r: "ProjectReport", parts: Sequence[Section]) -> bytes:
    from docx import Document

    doc = Document()
    doc.core_properties.title = _title(r)[:200]
    doc.add_heading(_title(r), level=0)
    doc.add_paragraph(_stamp(r))
    for s in parts:
        doc.add_heading(s.heading, level=1)
        if len(s.rows) == 1:
            doc.add_paragraph("Nothing to show yet.")
            continue
        table = doc.add_table(rows=0, cols=len(s.rows[0]))
        table.style = "Table Grid"
        for row in s.rows:
            for cell, text in zip(table.add_row().cells, row, strict=True):
                cell.text = text
    out = io.BytesIO()
    doc.save(out)
    return out.getvalue()


def _p(text: str) -> str:
    return escape(text).replace("\n", "<br/>")


def to_pdf(r: "ProjectReport", parts: Sequence[Section]) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import Flowable, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    styles = getSampleStyleSheet()
    body = styles["BodyText"]
    out = io.BytesIO()
    doc = SimpleDocTemplate(
        out, pagesize=A4, title=_title(r)[:200], leftMargin=18 * mm, rightMargin=18 * mm
    )
    story: list[Flowable] = [
        Paragraph(_p(_title(r)), styles["Title"]),
        Paragraph(_p(_stamp(r)), body),
        Spacer(1, 4 * mm),
    ]
    for s in parts:
        story.append(Paragraph(_p(s.heading), styles["Heading2"]))
        if len(s.rows) == 1:
            story.append(Paragraph("Nothing to show yet.", body))
            continue
        rows = [[Paragraph(_p(v), body) for v in row] for row in s.rows]
        table = Table(rows, repeatRows=1)
        table.setStyle(
            TableStyle(
                [
                    ("GRID", (0, 0), (-1, -1), 0.4, colors.grey),
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e8eef7")),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ]
            )
        )
        story += [table, Spacer(1, 3 * mm)]
    doc.build(story)
    return out.getvalue()


def render(r: "ProjectReport", fmt: str) -> bytes:
    parts = sections(r)
    if fmt == "xlsx":
        return to_xlsx(r, parts)
    if fmt == "docx":
        return to_docx(r, parts)
    if fmt == "pdf":
        return to_pdf(r, parts)
    raise ValueError(f"unknown report format {fmt!r}")
