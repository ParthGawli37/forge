"""Read an uploaded .xlsx or .csv into a plain table of strings, defensively.

Safety rules (ADR 0020):
- Only .xlsx and .csv. Macro-enabled (.xlsm), legacy binary (.xls) and anything else is refused.
- An .xlsx is a zip: it is refused if it carries a VBA project, has too many entries, or would
  expand beyond a fixed size (zip bombs). XML is parsed with defusedxml (no external entities).
- Cell values are read, never formulas (``data_only``); nothing in the file is executed.
- Size, row and column limits keep memory bounded.
"""

import csv
import io
import zipfile
from dataclasses import dataclass
from datetime import date, datetime, time

from forge_core.errors import InvalidError

MAX_UPLOAD_BYTES = 5 * 1024 * 1024
MAX_UNZIPPED_BYTES = 50 * 1024 * 1024
MAX_ZIP_ENTRIES = 500
MAX_ROWS = 2000
MAX_COLUMNS = 50
MAX_CELL = 10_000


class TransferError(InvalidError):
    """The file can't be imported; the message says why in plain words."""


@dataclass(frozen=True)
class Table:
    headers: list[str]
    rows: list[list[str]]
    sheet: str | None = None


def read_table(filename: str, data: bytes) -> Table:
    name = filename.lower().strip()
    if len(data) > MAX_UPLOAD_BYTES:
        raise TransferError(f"The file is larger than {MAX_UPLOAD_BYTES // (1024 * 1024)} MB.")
    if not data:
        raise TransferError("The file is empty.")
    if name.endswith(".csv"):
        return _table(_read_csv(data))
    if name.endswith(".xlsx"):
        return _read_xlsx(data)
    if name.endswith((".xlsm", ".xltm", ".xlsb")):
        raise TransferError("Macro-enabled workbooks are not accepted. Save it as .xlsx first.")
    if name.endswith(".xls"):
        raise TransferError("Old .xls workbooks are not supported. Save it as .xlsx first.")
    raise TransferError("Upload an Excel workbook (.xlsx) or a CSV file (.csv).")


def _decode(data: bytes) -> str:
    for encoding in ("utf-8-sig", "cp1252"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise TransferError("The CSV file isn't valid UTF-8 or Windows text.")


def _read_csv(data: bytes) -> list[list[str]]:
    text = _decode(data)
    if "\x00" in text:
        raise TransferError("This doesn't look like a CSV file.")
    try:
        dialect: type[csv.Dialect] | csv.Dialect = csv.Sniffer().sniff(
            text[:4096], delimiters=",;\t|"
        )
    except csv.Error:
        dialect = csv.excel
    try:
        rows: list[list[str]] = []
        for row in csv.reader(io.StringIO(text, newline=""), dialect):
            rows.append(row)
            if len(rows) > MAX_ROWS + 1:
                raise TransferError(f"The file has more than {MAX_ROWS} rows.")
        return rows
    except csv.Error as exc:
        raise TransferError(f"The CSV file couldn't be read: {exc}.") from None


def _check_zip(data: bytes) -> None:
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise TransferError("This isn't a valid .xlsx workbook.") from None
    with archive:
        entries = archive.infolist()
        if len(entries) > MAX_ZIP_ENTRIES:
            raise TransferError("The workbook has too many parts.")
        if sum(e.file_size for e in entries) > MAX_UNZIPPED_BYTES:
            raise TransferError("The workbook expands to more than 50 MB.")
        names = {e.filename.lower() for e in entries}
        if any(n.endswith("vbaproject.bin") for n in names):
            raise TransferError("The workbook contains macros. Save it as .xlsx without macros.")
        if "xl/workbook.xml" not in names:
            raise TransferError("This isn't a valid .xlsx workbook.")


def _cell(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    if isinstance(value, datetime | date | time):
        return value.isoformat()
    return str(value)


def _read_xlsx(data: bytes) -> Table:
    _check_zip(data)
    # Imported here: openpyxl is only needed for workbooks and is slow to import.
    import openpyxl

    try:
        book = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except Exception:  # openpyxl raises many types for malformed files
        raise TransferError("The workbook couldn't be read. Open and save it again.") from None
    try:
        sheet = book.worksheets[0] if book.worksheets else None
        if sheet is None:
            raise TransferError("The workbook has no sheets.")
        rows: list[list[str]] = []
        for raw in sheet.iter_rows(values_only=True):
            rows.append([_cell(v) for v in raw[: MAX_COLUMNS + 1]])
            if len(rows) > MAX_ROWS + 1:
                raise TransferError(f"The sheet has more than {MAX_ROWS} rows.")
        table = _table(rows)
        return Table(table.headers, table.rows, sheet.title)
    finally:
        book.close()


def _table(rows: list[list[str]]) -> Table:
    """First non-empty row is the header; trailing empty rows and columns are dropped."""
    cleaned = [[c.strip()[:MAX_CELL] for c in row] for row in rows]
    while cleaned and not any(cleaned[0]):
        cleaned.pop(0)
    while cleaned and not any(cleaned[-1]):
        cleaned.pop()
    if not cleaned:
        raise TransferError("The file has no rows.")
    headers = cleaned[0]
    width = max((i + 1 for row in cleaned for i, c in enumerate(row) if c), default=0)
    if width > MAX_COLUMNS:
        raise TransferError(f"The file has more than {MAX_COLUMNS} columns.")
    headers = (headers + [""] * width)[:width]
    if not any(headers):
        raise TransferError("The first row should hold column names.")
    headers = [h or f"Column {i + 1}" for i, h in enumerate(headers)]
    body = [(row + [""] * width)[:width] for row in cleaned[1:]]
    if len(body) > MAX_ROWS:
        raise TransferError(f"The file has more than {MAX_ROWS} rows.")
    return Table(headers, body)
