# ADR 0023: Defects with a life cycle, verification and evidence

- Status: Accepted
- Date: 2026-12-05

## Context

PRD FR-06 (defect management) and acceptance criterion 8: "a user can record and verify
defects". Defect triage moved here from M12 (ADR 0015). The device lab (ADR 0017) and the
Playwright import (M17 design doc) both need evidence: a PNG screenshot and a text log excerpt.

## Decision

- **Table `tf_defects` (RLS).** Numbered per project (`DEF-n`); the project row is locked while
  the next number is taken. Title, steps to reproduce, expected and actual result, notes,
  environment, severity (critical, major, minor, trivial, as in the knowledge base article),
  priority, status, reporter, assignee, links to a test case, a failed test result and an
  original defect (duplicates), source and signature (for M17), fixed-in and verified-in builds,
  last decision note, reopen count, closed time.
- **Assignee integrity in the database.** A composite foreign key
  `(workspace_id, assignee_id) -> app_memberships` means only a member can be assigned, and
  removing a member clears the assignee (`ON DELETE SET NULL (assignee_id)`). TESTFORGE never
  imports the workspace code to check it.
- **Life cycle as a small state machine** (`testforge/defects/lifecycle.py`):
  draft -> new or rejected; new -> open, in progress, rejected, deferred; open -> in progress,
  fixed, rejected, deferred; in progress -> fixed, open; fixed -> verified or open; verified ->
  closed or open; closed, rejected and deferred -> open. Back to open after fixed, verified or
  closed counts as a reopen. Rejecting or deferring needs a note. A forbidden move is a 409
  that lists the allowed ones; the API returns `allowed_transitions` so the UI shows only
  valid buttons. Status changes only through `POST /defects/{id}/transition`.
- **Evidence in the database.** `tf_defect_attachments` (RLS) stores PNG screenshots (5 MB,
  10,000 px per side, recognised by signature and IHDR, never by name or content type) and UTF-8
  text log excerpts (64 KB, no NUL bytes); up to 10 per defect. Files are served with
  `nosniff`, a sandbox CSP, `no-store`, a sanitised file name, and logs as attachments. The
  bytes column is deferred so lists never load it.
- **Triage help is deterministic and only suggested.** Severity from phrase rules with reasons
  (crash, data loss, security, blocked main flow -> critical; broken feature -> major; cosmetic
  -> trivial; otherwise minor); likely duplicates by word overlap (Jaccard >= 0.4) with open
  defects in the project. Nothing is changed until the tester chooses.
- **Permissions.** Any member reports, edits and moves defects. Only the reporter or an owner
  deletes a defect; only the uploader or an owner removes evidence.
- **Activity, no XP.** Reports and moves appear on the timeline with 0 XP, like test execution
  (ADR 0022).

## Consequences

- Criterion 8 is covered end to end: report from a failed result, mark fixed in a build,
  verify in a build, reopen if it comes back.
- Attachments in Postgres are simple and covered by RLS and backups, but they grow the
  database; object storage is the next step when hosting (TECHNICAL_DEBT).
- Draft and signature are ready for the Playwright import (M17).
