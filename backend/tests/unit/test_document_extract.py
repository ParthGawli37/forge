"""Reading documents into cited passages (ADR 0042): pure functions, no database."""

import io
import zipfile

import pytest
from docx import Document as WordDocument
from openpyxl import Workbook

from testforge.documents import extract


def _passages(name: str, data: bytes, size: int = extract.PASSAGE_CHARS) -> list[extract.Passage]:
    return extract.passages(extract.extract(name, data), size)


def test_markdown_passages_follow_headings_and_cite_lines() -> None:
    text = (
        "# Login\n\nUsers sign in with email.\nLocked after 5 tries.\n\n"
        "## Reset\n\n```\n# not a heading\n```\nA link is emailed.\n"
    )
    parts = _passages("spec.md", text.encode())

    assert [(p.locator, p.heading) for p in parts] == [
        ("lines 1-4", "Login"),
        ("lines 6-11", "Reset"),
    ]
    assert parts[0].text == "# Login\nUsers sign in with email.\nLocked after 5 tries."
    assert "# not a heading" in parts[1].text
    assert [p.ordinal for p in parts] == [1, 2]


def test_long_text_splits_into_passages_within_the_size() -> None:
    text = "\n".join(f"Requirement {n}: the cart keeps items." for n in range(1, 61))
    parts = _passages("notes.txt", text.encode(), size=200)

    assert len(parts) > 5
    assert all(len(p.text) <= 200 for p in parts)
    assert parts[0].locator.startswith("lines 1-")
    joined = "\n".join(p.text for p in parts)
    assert joined.count("Requirement") == 60


def test_one_very_long_line_is_cut_into_pieces_with_the_same_line() -> None:
    parts = _passages("one.txt", ("x" * 450).encode(), size=200)

    assert [p.locator for p in parts] == ["line 1", "line 1", "line 1"]
    assert sum(len(p.text) for p in parts) == 450


def test_csv_rows_are_cited_by_row() -> None:
    parts = _passages("cases.csv", b"id,need\n1,login works\n\n3,logout works\n")

    assert parts[0].locator == "rows 1-4"
    assert "3\tlogout works" in parts[0].text


def test_excel_sheets_are_separate_places() -> None:
    wb = Workbook()
    ws = wb.active
    assert ws is not None
    ws.title = "Login"
    ws.append(["Case", "Expected"])
    ws.append(["Wrong password", "Error shown"])
    other = wb.create_sheet("Cart")
    other.append(["Add item", "Count is 1"])
    out = io.BytesIO()
    wb.save(out)

    parts = _passages("cases.xlsx", out.getvalue())

    assert [p.locator for p in parts] == ["sheet Login, rows 1-2", "sheet Cart, row 1"]
    text, truncated = extract.plain_text("cases.xlsx", out.getvalue(), 10_000)
    assert text.startswith("## Sheet: Login\nCase\tExpected") and not truncated


def test_word_headings_start_passages_and_tables_are_kept() -> None:
    doc = WordDocument()
    doc.add_heading("Payments", level=1)
    doc.add_paragraph("Cards are charged once.")
    doc.add_heading("Refunds", level=1)
    doc.add_paragraph("Refunds take 5 days.")
    table = doc.add_table(rows=2, cols=2)
    table.cell(0, 0).text = "Card"
    table.cell(0, 1).text = "Result"
    table.cell(1, 0).text = "Expired"
    table.cell(1, 1).text = "Declined"
    out = io.BytesIO()
    doc.save(out)

    parts = _passages("spec.docx", out.getvalue())

    assert [p.heading for p in parts] == ["Payments", "Refunds", "Table 1"]
    assert parts[0].locator == "paragraphs 1-2"
    assert parts[2].text == "Card\tResult\nExpired\tDeclined"


def _pdf(pages: list[str]) -> bytes:
    """A minimal PDF with one line of text per page."""
    objects = ["<< /Type /Catalog /Pages 2 0 R >>"]
    kids = " ".join(f"{3 + 2 * i} 0 R" for i in range(len(pages)))
    objects.append(f"<< /Type /Pages /Kids [{kids}] /Count {len(pages)} >>")
    font = 3 + 2 * len(pages)
    for i, line in enumerate(pages):
        objects.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 300 200] /Contents {4 + 2 * i} 0 R "
            f"/Resources << /Font << /F1 {font} 0 R >> >> >>"
        )
        stream = f"BT /F1 12 Tf 20 100 Td ({line}) Tj ET"
        objects.append(f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream")
    objects.append("<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    out = b"%PDF-1.4\n"
    offsets = []
    for n, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{n} 0 obj\n{body}\nendobj\n".encode()
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    out += b"".join(f"{o:010d} 00000 n \n".encode() for o in offsets)
    out += (
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    )
    return out


def test_pdf_passages_cite_the_page() -> None:
    parts = _passages("spec.pdf", _pdf(["Login needs email", "Cart keeps items"]))

    assert [(p.locator, p.text) for p in parts] == [
        ("page 1, line 1", "Login needs email"),
        ("page 2, line 1", "Cart keeps items"),
    ]


def test_binary_files_are_refused() -> None:
    with pytest.raises(extract.ExtractError, match="isn't a document"):
        extract.extract("photo.png", b"\x89PNG\r\n\x1a\n\x00\x00")


def test_broken_office_file_gives_a_readable_error() -> None:
    with pytest.raises(extract.ExtractError, match=r"Couldn't read bad\.docx"):
        extract.extract("bad.docx", b"not a zip")


def test_text_past_the_budget_is_cut_and_marked() -> None:
    doc = extract.extract("big.txt", ("word " * 100 + "\n").encode() * 50, max_chars=1_000)

    assert doc.truncated
    assert doc.char_count <= 1_000


def test_zip_bombs_are_refused_before_parsing() -> None:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("word/document.xml", b"0" * (extract.MAX_ZIP_EXPANDED + 1))
    with pytest.raises(extract.ExtractError, match="too large once unpacked"):
        extract.extract("bomb.docx", out.getvalue())


def test_file_formats_come_from_the_extension() -> None:
    assert extract.file_format("A.XLSM") == "xlsx"
    assert extract.file_format("notes.markdown") == "md"
    assert extract.file_format("README") == "txt"


def test_a_shorter_fence_does_not_close_a_longer_one() -> None:
    text = "# Start\n````\n```\n# inside code\n````\n# After\ntext\n"
    parts = _passages("a.md", text.encode())

    assert [p.heading for p in parts] == ["Start", "After"]


def test_nul_characters_are_dropped() -> None:
    parts = _passages("a.csv", b"login\x00 works\n")

    assert parts[0].text == "login works"


def test_word_tables_stay_where_they_are_in_the_document() -> None:
    doc = WordDocument()
    doc.add_paragraph("Before")
    table = doc.add_table(rows=1, cols=1)
    table.cell(0, 0).text = "Cell"
    doc.add_paragraph("After")
    out = io.BytesIO()
    doc.save(out)

    parts = _passages("t.docx", out.getvalue())

    assert [(p.heading, p.text) for p in parts] == [
        ("", "Before"),
        ("Table 1", "Cell\nAfter"),
    ]


def test_plain_text_limit_includes_sheet_headings() -> None:
    wb = Workbook()
    ws = wb.active
    assert ws is not None
    ws.title = "Data"
    ws.append(["x" * 60])
    out = io.BytesIO()
    wb.save(out)

    text, truncated = extract.plain_text("d.xlsx", out.getvalue(), 61)

    assert len(text) == 61 and truncated


def test_csv_fields_larger_than_the_default_limit_are_read() -> None:
    parts = _passages("big.csv", b'"' + b"a" * 200_000 + b'",b\n')

    assert sum(len(p.text) for p in parts) == 200_002


def test_a_fence_with_text_after_it_does_not_close_the_block() -> None:
    text = "```\n``` python\n# inside\n```\n# After\nx\n"
    parts = _passages("a.md", text.encode())

    assert [p.heading for p in parts] == ["", "After"]


def test_sheets_past_the_work_limits_are_marked_partial(monkeypatch: pytest.MonkeyPatch) -> None:
    wb = Workbook()
    ws = wb.active
    assert ws is not None
    ws.append(["a", None, None])
    ws.append(["b"])
    ws.append(["c"])
    out = io.BytesIO()
    wb.save(out)
    monkeypatch.setattr(extract, "MAX_ROWS", 2)

    doc = extract.extract("s.xlsx", out.getvalue())

    assert doc.truncated
    assert [t for _, t in doc.segments[0].units] == ["a", "b"]


def test_nul_characters_never_reach_a_heading() -> None:
    parts = _passages("a.md", b"a" * 4096 + b"\n# hello\x00world\nbody\n")

    assert parts[-1].heading == "helloworld"


def _without_sizes(wb: Workbook) -> bytes:
    """Save the workbook with every sheet's <dimension> tag removed."""
    import re

    out = io.BytesIO()
    wb.save(out)
    stripped = io.BytesIO()
    with (
        zipfile.ZipFile(io.BytesIO(out.getvalue())) as src,
        zipfile.ZipFile(stripped, "w") as dst,
    ):
        for item in src.infolist():
            data = src.read(item.filename)
            if item.filename.startswith("xl/worksheets/"):
                data = re.sub(rb"<dimension\b[^>]*/>", b"", data)
            dst.writestr(item, data)
    return stripped.getvalue()


@pytest.mark.parametrize("column", ["GS", "GT", "XFD"])  # columns 201, 202 and the last
def test_sheets_without_a_size_still_report_columns_past_the_limit(column: str) -> None:
    wb = Workbook()
    ws = wb.active
    assert ws is not None
    ws["A1"] = "intro"
    ws["A2"] = "more"
    ws[f"{column}2"] = "needle"

    doc = extract.extract("s.xlsx", _without_sizes(wb))

    assert doc.truncated
    assert doc.segments[0].units == [(1, "intro"), (2, "more")]


def test_sheets_without_a_size_still_report_rows_past_the_limit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(extract, "MAX_ROWS", 3)
    wb = Workbook()
    ws = wb.active
    assert ws is not None
    for n in range(1, 6):
        ws[f"A{n}"] = f"row {n}"

    doc = extract.extract("s.xlsx", _without_sizes(wb))

    assert doc.truncated
    assert [u[0] for u in doc.segments[0].units] == [1, 2, 3]


def test_an_empty_sheet_without_a_size_does_not_stop_the_next_sheet() -> None:
    wb = Workbook()
    wb.create_sheet("Data")["A1"] = "useful text"

    doc = extract.extract("s.xlsx", _without_sizes(wb))

    assert not doc.truncated
    assert [(seg.label, seg.units) for seg in doc.segments] == [
        ("sheet Data", [(1, "useful text")])
    ]


def test_many_sparse_rows_with_far_cells_stay_bounded() -> None:
    import time

    wb = Workbook()
    ws = wb.active
    assert ws is not None
    for n in range(1, 5001):
        ws.cell(row=n, column=1, value=f"row {n}")
        ws.cell(row=n, column=16384, value="far")  # column XFD on every row

    data = _without_sizes(wb)
    started = time.monotonic()
    doc = extract.extract("s.xlsx", data)
    elapsed = time.monotonic() - started

    assert doc.truncated
    assert len(doc.segments[0].units) == 5000
    assert all("far" not in text for _, text in doc.segments[0].units)
    assert elapsed < 10  # each row is read without padding out to column XFD
