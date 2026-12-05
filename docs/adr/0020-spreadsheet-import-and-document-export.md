# ADR 0020: Spreadsheet import and Excel, CSV, PDF and Word export

- Status: Accepted
- Date: 2026-12-05

## Context

Parth asked to "import and export data by uploading files and downloading packaged files in
Excel, PDF or Word" (5 Dec 2026). Testers usually already have test cases in spreadsheets, and
managers want documents. The PRD has no file import or export, so this is new scope (logged in
the departures table). Uploaded office files are a classic attack surface: macros, zip bombs,
XML external entities, and formula injection in files we produce.

## Decision

- **Pure transfer package** `testforge/transfer`: `read_table` (bytes → headers and string
  rows), `suggest_mapping`, `build_cases` and `export_cases`. No database and no web framework;
  the DB side is `testforge/transfer_service.py` and HTTP is `forge_app/api/transfer.py`.
- **Import formats: .xlsx and .csv only.** `.xlsm`, `.xltm`, `.xlsb` and `.xls` are refused with
  a plain message. An `.xlsx` is checked as a zip first: refused if it contains a VBA project
  (even when renamed), has more than 500 entries, or expands beyond 50 MB. openpyxl reads
  values only (`read_only`, `data_only`), with defusedxml installed so XML entities are not
  resolved. Limits: 5 MB upload, 2,000 rows, 50 columns, 10,000 characters per cell.
  CSV: UTF-8 (BOM tolerated) or Windows-1252, delimiter sniffed among `, ; tab |`.
- **Preview, map, confirm.** `POST .../imports/preview` returns headers, the guessed or chosen
  column mapping, the first 50 cases, issues per row and which suites would be created.
  `POST .../imports` takes the same file plus the confirmed mapping and creates everything in
  one transaction, or nothing if any row has a blocking issue. Files are never stored on the
  server: the browser sends the file twice. Unknown priority or status values become medium or
  draft with a note, so a sheet full of "Passed" (an execution result) still imports.
- **Layouts.** One row per case with numbered multi-line steps and expected results, or one row
  per step where rows without a title continue the case above. Numbered expected results are
  placed by number; a single unnumbered result goes to the last step. Suites match
  case-insensitively and missing ones are created.
- **Export** `GET .../export?format=xlsx|csv|pdf|docx&status=` streams a download
  (`Content-Disposition: attachment`, `Cache-Control: no-store`). Libraries: openpyxl (MIT),
  python-docx (MIT), reportlab (BSD; chosen over fpdf2, which is LGPL). Spreadsheet cells
  starting with `= + - @`, tab or CR get a leading apostrophe (formula injection). The Excel
  and CSV layout is the import layout, so files round-trip.
- **Activity.** An import adds one `cases.imported` timeline event with 0 XP (ADR 0019): bulk
  rows are not QA work done in FORGE, and XP per row would make importing a way to farm levels.

## Consequences

- Testers can bring existing suites into FORGE in a minute, and hand out PDF or Word copies.
- The upload goes over the network twice; fine at 5 MB.
- reportlab's built-in fonts cover Latin-1 only; titles in other scripts need an embedded
  Unicode font (technical debt).
- Defects, runs, activity and reports gain exports in their own milestones (M16, M15, M19),
  reusing `export.py`.
