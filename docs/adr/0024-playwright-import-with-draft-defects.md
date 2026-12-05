# ADR 0024: Playwright import with draft defects reviewed by a person

- Status: Accepted
- Date: 2026-12-05

## Context

PRD criterion 9 ("import Playwright results") and FR-07. The design doc "Playwright report
import to draft defects" (5 Dec 2026, decisions D1 to D7) was written before M13 (agent runtime),
M15 (test runs) and M16 (defects) existed. It proposed separate `import_jobs`, `draft_defects` and
`draft_defect_results` tables and a dedicated agent task with per-item approvals. With the tables
that now exist, a smaller design meets the same goals.

## Decision

- **Parser and drafting are pure functions** in `testforge/playwright/` (report, signatures,
  grouping, templates), as designed: final attempt wins, ANSI stripped, common secrets redacted,
  message 8 KB and stack 16 KB caps, attachment paths only (D6), 20 MB, 64 levels deep and
  20,000 tests at most, unknown fields ignored, old versions warned. Signature: normalised first
  error line plus `file:line`, SHA-1, 16 hex characters. Failures are unexpected outcomes on the
  final attempt (failed, timed out, interrupted); flaky tests and `test.fail()` are not (D3).
  Tests are checked against a **real 1.65.2 report** produced by a small sample project in
  `backend/tests/fixtures/playwright/`.
- **An import is a completed test run** (`tf_test_runs.source = playwright`) with one result per
  test per browser project. Columns added for tool version, build, start and duration, flaky
  count and the file's SHA-256 (unique per project, so the same file returns the first run).
  Results gained the test id, `file:line`, browser, duration, retries, flaky flag, signature
  and attachment paths. The raw file is never stored (D2). Passed, flaky and expected failures
  map to passed; interrupted to blocked.
- **Drafts are defects in the `draft` state** (ADR 0023) instead of a separate table. They have
  `source = playwright` and the signature, are excluded from active views, and link to the
  first failing result. One draft per distinct failure, at most 50 per import (the rest are
  counted). A signature that already has a draft is not drafted again. When an open defect
  has the same signature, the draft carries `duplicate_of_id` as a merge suggestion.
- **Review is the approval gate.** `POST /projects/{id}/defects/drafts/decision` approves
  (draft -> new), rejects, or merges (rejected with `duplicate_of_id`) any number of drafts
  in one transaction with row locks. Drafts that were already decided give a 409, and a bad
  item changes nothing. Each decision writes a FORGE CORE audit event (`draft.approved`,
  `draft.rejected`, `draft.merged`); the import writes `import.created`.
- **No agent run for this flow.** Criterion 6 is already met by the M13 runtime. Grouping is a
  deterministic function, not a multi-step plan, so a run would add ceremony without new
  safety. The per-draft decision gives finer control than the runtime's one approval per run.
- **Roles:** Owner and Member (MVP-003); any member may review (D4 adapted). Upload only (D5).
  Imports are rate limited to 10 a minute per user.

## Consequences

- Criterion 9 is met end to end, and drafts reuse the defect pages, life cycle and evidence.
- `test_case_id` stays empty for imported results; matching automated tests to manual cases is
  later work, as in the design.
- Fuzzy duplicate matching, CI ingestion with tokens, and artifact upload remain later work.
