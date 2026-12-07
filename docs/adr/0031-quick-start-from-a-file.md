# ADR 0031: Quick start from a dropped or browsed file

- Status: Accepted
- Date: 2026-12-07

## Context

Parth asked (7 Dec 2026) to "quick start the work from new project or existing file", with
drag and drop and a way to search his files. Until now, starting from a file took five steps:
create a project, open it, find "Import or export" (or Test runs for a Playwright report),
pick the file, then preview. The import endpoints already exist and are tested: spreadsheet
import with preview and mapping (ADR 0020) and Playwright report import (ADR 0024).

A web page cannot search a person's disk. The browser's file picker (`<input type="file">`)
opens the operating system's own dialog, which has search built in; the File System Access
API adds folder access only in Chromium and still needs a picker. PDF and Word are export
formats only (ADR 0020); there is no PDF or Word import.

## Decision

1. A **Quick start** panel on Mission control and the Projects page, with a drop zone and a
   "Browse files" button that opens the system file picker. A file dropped anywhere on the
   page while the panel waits for one is caught too, so a missed drop does not make the
   browser open the file and leave FORGE.
2. The file is **classified on the client** by extension and size before anything is sent:
   `.xlsx` and `.csv` are test cases (5 MB), `.json` is a Playwright report (20 MB). PDF, Word,
   `.xls` and `.xlsm` get a specific explanation and a way forward. The server still checks
   everything; the client check only makes the answer quick.
3. The user picks **a new project** (name suggested from the file name) or **an existing
   one**. Only creating a new project writes anything here.
4. The file is **handed over in memory** to the existing import page for its kind (spreadsheet
   import preview, or the Playwright import form preselected). No new endpoint and no second
   import path: the preview, mapping, limits and audit stay where they are, and nothing from
   the file is saved until the user confirms there. A reload loses the handed-over file,
   which is safe; the page then asks for it again.

## Alternatives considered

- **A new combined "create project and import" endpoint.** Saves a round trip but duplicates
  the import validation and skips the preview, which is the step that prevents bad imports.
- **Uploading the file immediately on drop.** Faster, but sends data before the user has
  chosen where it goes.
- **Passing the File in router state.** Works in browsers (File is structured-cloneable) but
  writes it into session history; an in-memory hand-off is simpler and leaves nothing behind.
- **Folder access with the File System Access API.** Chromium only, more permissions, and not
  needed for one file at a time.

## Consequences

- Starting from a file is two actions (drop, then one button) instead of five.
- PDF and Word import remain out of scope; the panel says so plainly instead of failing.
- The window-level drop guard is active only while the panel is mounted and waiting.
