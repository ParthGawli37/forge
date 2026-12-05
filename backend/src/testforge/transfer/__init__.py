"""Import test cases from spreadsheets and export them as Excel, CSV, PDF or Word.

Pure functions over bytes and plain data: no database, no web framework. The app layer reads
the upload, calls ``read_table`` -> ``suggest_mapping`` -> ``build_cases`` for a preview, and
the same again to commit (the file is uploaded twice rather than stored on the server).
"""

from testforge.transfer.export import EXPORT_FORMATS, ExportCase, export_cases
from testforge.transfer.mapping import (
    FIELDS,
    ImportedCase,
    ImportResult,
    RowIssue,
    build_cases,
    suggest_mapping,
)
from testforge.transfer.tables import (
    MAX_COLUMNS,
    MAX_ROWS,
    MAX_UPLOAD_BYTES,
    Table,
    TransferError,
    read_table,
)

__all__ = [
    "EXPORT_FORMATS",
    "FIELDS",
    "MAX_COLUMNS",
    "MAX_ROWS",
    "MAX_UPLOAD_BYTES",
    "ExportCase",
    "ImportResult",
    "ImportedCase",
    "RowIssue",
    "Table",
    "TransferError",
    "build_cases",
    "export_cases",
    "read_table",
    "suggest_mapping",
]
