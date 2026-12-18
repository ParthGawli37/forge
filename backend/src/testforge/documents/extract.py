"""Read a document's bytes into text segments, then into passages that can be cited.

A segment is one place in the file (a PDF page, a spreadsheet sheet, or the whole body of a
text or Word file) holding numbered units: lines, paragraphs or rows. Passages group
neighbouring units, up to ``PASSAGE_CHARS``, never across a segment or a heading, and each
records where it came from ("page 3, lines 4-18"), so an answer can point back to it.

Pure functions on bytes: no database, no web framework. Zip-based formats are checked for
zip bombs before a library opens them.
"""

import csv
import io
import re
import zipfile
from dataclasses import dataclass, field
from typing import Any

MAX_BYTES = 10 * 1024 * 1024
MAX_CHARS = 2_000_000  # text kept from one file
MAX_PDF_PAGES = 500
PASSAGE_CHARS = 1_500
MAX_ROWS = 100_000  # spreadsheet rows read per sheet, empty ones included
MAX_COLUMNS = 200
MAX_ZIP_ENTRIES = 2_000
MAX_ZIP_EXPANDED = 100 * 1024 * 1024
FORMATS = ("txt", "md", "csv", "xlsx", "docx", "pdf")
_HEADING = re.compile(r"^\s{0,3}#{1,6}\s+(.+?)\s*#*\s*$")
_FENCE = re.compile(r"^\s{0,3}(`{3,}|~{3,})(.*)$")
# A valid CSV field may be as large as the whole upload (the default limit is 128 KB).
csv.field_size_limit(MAX_BYTES)


class ExtractError(ValueError):
    """The file cannot be read; the message is safe to show."""


@dataclass(slots=True)
class Segment:
    label: str  # "page 3", "sheet Login" or "" for a flat file
    unit: str  # line | paragraph | row
    units: list[tuple[int, str]] = field(default_factory=list)
    # Unit numbers that are headings, with the heading text.
    headings: dict[int, str] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class Passage:
    ordinal: int
    locator: str
    heading: str
    text: str


@dataclass(frozen=True, slots=True)
class Extracted:
    format: str
    segments: list[Segment]
    truncated: bool

    @property
    def char_count(self) -> int:
        return sum(len(t) for s in self.segments for _, t in s.units)


def file_format(name: str) -> str:
    ext = name.lower().rsplit(".", 1)[-1] if "." in name else ""
    if ext in ("xlsx", "xlsm"):
        return "xlsx"
    if ext in ("md", "markdown"):
        return "md"
    if ext in ("docx", "pdf", "csv"):
        return ext
    return "txt"


def extract(name: str, data: bytes, max_chars: int = MAX_CHARS) -> Extracted:
    if len(data) > MAX_BYTES:
        raise ExtractError("The document is larger than 10 MB.")
    fmt = file_format(name)
    budget = _Budget(max_chars)
    try:
        if fmt == "xlsx":
            segments = _xlsx(data, budget)
        elif fmt == "docx":
            segments = [_docx(data, budget)]
        elif fmt == "pdf":
            segments = _pdf(data, budget)
        elif fmt == "csv":
            segments = [_csv(data, budget)]
        else:
            if b"\x00" in data[:4096]:
                raise ExtractError(
                    "That file isn't a document FORGE can read (text, Markdown, CSV, Excel, "
                    "Word, PDF)."
                )
            segments = [_lines(data.decode("utf-8-sig", errors="replace"), budget, fmt == "md")]
    except ExtractError:
        raise
    except Exception as exc:
        raise ExtractError(f"Couldn't read {name[:200]}: {exc.__class__.__name__}") from None
    return Extracted(fmt, [s for s in segments if s.units], budget.full)


def plain_text(name: str, data: bytes, max_chars: int) -> tuple[str, bool]:
    """The document as one text, for a chat prompt. Sheets and pages get a heading line."""
    doc = extract(name, data, max_chars)
    parts: list[str] = []
    for seg in doc.segments:
        if seg.label.startswith("sheet "):
            parts.append(f"## Sheet: {seg.label[6:]}")
        parts.extend(t for _, t in seg.units)
    text = "\n".join(parts)
    return text[:max_chars], doc.truncated or len(text) > max_chars


def passages(doc: Extracted, size: int = PASSAGE_CHARS) -> list[Passage]:
    out: list[Passage] = []
    for seg in doc.segments:
        group = _Group(seg, out)
        for number, text in seg.units:
            if number in seg.headings:
                group.flush()
                group.heading = seg.headings[number]
            elif group.units and group.chars + len(text) > size:
                group.flush()
            if len(text) > size:  # one very long unit: split it on its own
                group.flush()
                for start in range(0, len(text), size):
                    group.add(number, text[start : start + size])
                    group.flush()
                continue
            group.add(number, text)
        group.flush()
    return out


class _Group:
    """Neighbouring units of one segment that become one passage."""

    def __init__(self, seg: Segment, out: list[Passage]) -> None:
        self.seg = seg
        self.out = out
        self.heading = ""
        self.units: list[tuple[int, str]] = []
        self.chars = 0

    def add(self, number: int, text: str) -> None:
        self.units.append((number, text))
        self.chars += len(text) + 1

    def flush(self) -> None:
        if not self.units:
            return
        text = "\n".join(t for _, t in self.units).strip()
        if text:
            first, last = self.units[0][0], self.units[-1][0]
            unit = self.seg.unit
            span = f"{unit} {first}" if first == last else f"{unit}s {first}-{last}"
            locator = f"{self.seg.label}, {span}" if self.seg.label else span
            self.out.append(Passage(len(self.out) + 1, locator, self.heading[:200], text))
        self.units = []
        self.chars = 0


class _Budget:
    def __init__(self, limit: int) -> None:
        self.left = limit
        self.full = False

    def take(self, text: str) -> str | None:
        """The text if it still fits, cut at the limit; None once the budget is spent.

        NUL characters are dropped: Postgres text cannot hold them."""
        text = text.replace("\x00", "")
        if self.left <= 0:
            self.full = True
            return None
        if len(text) > self.left:
            self.full = True
            text = text[: self.left]
        self.left -= len(text) + 1
        return text


def _lines(text: str, budget: _Budget, markdown: bool) -> Segment:
    seg = Segment("", "line")
    fence = ""  # the open code fence, if any
    for number, raw in enumerate(text.splitlines(), start=1):
        line = raw.rstrip()
        if markdown and (f := _FENCE.match(line)):
            marker = f.group(1)
            if not fence:
                fence = marker
            elif marker[0] == fence[0] and len(marker) >= len(fence) and not f.group(2).strip():
                fence = ""
        if not line.strip():
            continue
        kept = budget.take(line)
        if kept is None:
            break
        seg.units.append((number, kept))
        if markdown and not fence and (m := _HEADING.match(kept)):
            seg.headings[number] = m.group(1)
    return seg


def _csv(data: bytes, budget: _Budget) -> Segment:
    seg = Segment("", "row")
    rows = csv.reader(io.StringIO(data.decode("utf-8-sig", errors="replace")))
    for number, row in enumerate(rows, start=1):
        if not any(c.strip() for c in row):
            continue
        kept = budget.take("\t".join(row))
        if kept is None:
            break
        seg.units.append((number, kept))
    return seg


def _xlsx(data: bytes, budget: _Budget) -> list[Segment]:
    from openpyxl import load_workbook

    check_zip(data)
    wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    segments: list[Segment] = []
    try:
        for ws in wb.worksheets:
            seg = Segment(f"sheet {ws.title}", "row")
            segments.append(seg)
            # Rows or columns past the work limits are not read: say the text is partial.
            sized = ws.max_row is not None and ws.max_column is not None
            if sized and ((ws.max_row or 0) > MAX_ROWS or (ws.max_column or 0) > MAX_COLUMNS):
                budget.full = True
            if not sized and _cells_past_the_columns(ws):
                budget.full = True
            # A sheet without a size is never measured in full (that scan has no limit):
            # one row past the limit is read to see whether more is there.
            extra = 0 if sized else 1
            rows = ws.iter_rows(max_row=MAX_ROWS + extra, max_col=MAX_COLUMNS, values_only=True)
            for number, row in enumerate(rows, start=1):
                if number > MAX_ROWS:
                    budget.full = True
                    break
                cells = ["" if v is None else str(v) for v in row]
                while cells and not cells[-1].strip():
                    cells.pop()  # padding up to the sheet's width is not text
                if not any(c.strip() for c in cells):
                    continue
                kept = budget.take("\t".join(cells))
                if kept is None:
                    return segments
                seg.units.append((number, kept))
    finally:
        wb.close()
    return segments


def _cells_past_the_columns(ws: Any) -> bool:
    """Whether an unsized sheet has any cell right of MAX_COLUMNS, within MAX_ROWS rows.

    Each row comes back holding only its cells past the limit, so a row without such cells
    costs nothing, and the scan stops at the first row that has one.
    """
    rows = ws.iter_rows(min_col=MAX_COLUMNS + 1, max_row=MAX_ROWS, values_only=True)
    return any(len(row) > 0 for row in rows)


def _docx(data: bytes, budget: _Budget) -> Segment:
    from docx import Document
    from docx.table import Table

    check_zip(data)
    doc = Document(io.BytesIO(data))
    seg = Segment("", "paragraph")
    number = 0
    tables = 0
    # Paragraphs and tables in the order they appear in the document.
    for block in doc.iter_inner_content():
        if isinstance(block, Table):
            tables += 1
            first = True
            for row in block.rows:
                text = "\t".join(c.text.strip() for c in row.cells)
                if not text.strip():
                    continue
                number += 1
                kept = budget.take(text)
                if kept is None:
                    return seg
                seg.units.append((number, kept))
                if first:
                    seg.headings[number] = f"Table {tables}"
                    first = False
            continue
        number += 1
        text = block.text.strip()
        if not text:
            continue
        kept = budget.take(text)
        if kept is None:
            return seg
        seg.units.append((number, kept))
        style = (block.style.name if block.style is not None else "") or ""
        if style.lower().startswith(("heading", "title")):
            seg.headings[number] = kept
    return seg


def _pdf(data: bytes, budget: _Budget) -> list[Segment]:
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(data))
    segments: list[Segment] = []
    for page_no, page in enumerate(reader.pages[:MAX_PDF_PAGES], start=1):
        seg = Segment(f"page {page_no}", "line")
        segments.append(seg)
        for number, raw in enumerate((page.extract_text() or "").splitlines(), start=1):
            if not raw.strip():
                continue
            kept = budget.take(raw.rstrip())
            if kept is None:
                return segments
            seg.units.append((number, kept))
    if len(reader.pages) > MAX_PDF_PAGES:
        budget.full = True
    return segments


def check_zip(data: bytes) -> None:
    """Refuse zip bombs before a library inflates the package."""
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        infos = zf.infolist()
        if len(infos) > MAX_ZIP_ENTRIES:
            raise ExtractError("The document has too many parts.")
        total = 0
        for info in infos:
            with zf.open(info) as part:
                while chunk := part.read(1 << 20):
                    total += len(chunk)
                    if total > MAX_ZIP_EXPANDED:
                        raise ExtractError("The document is too large once unpacked.")
