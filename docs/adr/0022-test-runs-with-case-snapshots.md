# ADR 0022: Test runs hold a snapshot of each case

- Status: Accepted
- Date: 2026-12-05

## Context

PRD FR-06 asks for test execution: run test cases, record pass, fail and blocked, and track
progress. A run is evidence of what was tested on a given build. If results only pointed at
live test cases, editing or deleting a case later would silently rewrite history.

## Decision

- **Two tables, both with RLS.** `tf_test_runs` (name, environment, open or completed, who
  started it, when it was completed) and `tf_test_results` (one row per case in the run).
  Composite foreign keys `(workspace_id, run_id)` and `(workspace_id, test_case_id)` keep a
  result inside its workspace; `tf_test_cases` gained a unique `(workspace_id, id)` for that.
- **Snapshot at start.** Each result copies the case's title, preconditions, steps, priority
  and suite name. `test_case_id` is kept as a link and set to NULL if the case is deleted.
  Editing a case never changes a run.
- **What a run holds.** By default every *ready* case of the project, ordered by suite, then
  priority (critical first), then title. The API also accepts explicit `case_ids`, a suite,
  or other statuses. At most 2,000 cases per run.
- **Results.** `untested`, `passed`, `failed`, `blocked`, `skipped`, with an optional note and
  a per-step outcome (`passed`, `failed`, `blocked`) keyed by the snapshot's step ids. Only
  open runs accept results (409 otherwise); a completed run can be reopened.
- **Counts.** `executed` = everything except untested. `pass_rate` = passed / (passed + failed
  + blocked); skipped is excluded, and it is null until something ran. Computed by a grouped
  query, never stored.
- **Activity, no XP.** Starting, completing and each changed result appear on the activity
  timeline. They earn 0 XP: the agreed XP rules (with the redesign thread) do not include
  execution, and scoring repeated clicks would reward noise. A scoring rule can be added later
  with an ADR.
- **Routes.** `/w/{id}/projects/{project_id}/test-runs` (list, start) and
  `/w/{id}/test-runs/{test_run_id}` (read, rename, delete, results, complete, reopen). The path
  parameter is `test_run_id` so it never collides with agent runs (`/runs/{run_id}`).

## Consequences

- Runs are trustworthy history, at the cost of copying step JSON per result.
- Failed results are the natural source for defects in M16 (link a defect to a result).
- There is no assignment of cases to testers or a run plan across builds yet (TECHNICAL_DEBT).
