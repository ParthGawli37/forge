# ADR 0029: Flaky test detection from stored run history, scored by fixed rules

- Status: Accepted
- Date: 2026-12-06

## Context

Parth asked (6 Dec 2026) for TESTFORGE to check for flaky tests. Until now the product only
counted results that Playwright itself marked "flaky" (failed, then passed on a retry) in the
last 20 runs (ADR 0026). That misses most flakiness: a manual or automated test that passes on
Monday and fails on Tuesday with no code change never gets a retry flag. It also cannot tell a
flaky test from a regression (a test that started failing and keeps failing), which needs a fix,
not a quarantine.

The PRD and SAD do not mention flaky tests. This is a new capability inside FR-06 (reports and
analytics) and FR-07 (automation support); no source document is contradicted.

## Decision

- **Compute on request from stored results; no new tables, no migration.** `tf_test_results`
  already holds status, the retry flag, the tool's test id, browser, failure signature and note;
  `tf_test_runs` holds the build label. One narrow query loads the passed and failed results of
  the project's last 60 runs (blocked, skipped and untested say nothing about the test itself).
- **Identity.** A manual result follows its test case. An imported result follows the tool's
  test id per browser project, so the same Playwright test in two browsers is two histories of
  one family. Results with neither fall back to title, location and browser.
- **Three signals per test**, each between 0 and 1, over its last 30 executions:
  - *retry*: share of executions that failed and then passed on a retry;
  - *same build*: among build labels run two or more times, the share with both outcomes;
  - *flip*: pass/fail changes beyond the first, over the changes possible beyond the first.
    One change is a regression or a fix, so PPPPFFFF scores 0 and PFPFPF scores 1.
- **Score = noisy-OR**: 100 × (1 − (1 − retry)(1 − same build)(1 − flip)). One strong signal is
  enough; agreeing signals add up; the result never passes 100. It is a weight of evidence, not
  a probability, and the UI says how it is computed.
- **Verdicts from fixed thresholds**: flaky ≥ 40, suspect 15 to 39; *failing* when 80% or more
  failed including the latest run with no flaky signal (a broken test, not a flaky one);
  *insufficient* below 3 executions unless a retry already showed flakiness; otherwise stable.
  Confidence: low under 5 executions, medium under 10, high from 10.
- **Decision policy for the next step**: quarantine only with medium confidence and a score of
  70 or more, or high confidence (one bad night is a reason to look, not to pull a test);
  otherwise investigate; monitor a suspect; fix a failing test.
- **Likely causes from rules**: the dominant error kind of the failures (timeouts, navigation,
  assertions, errors; same classifier as the Playwright import), two or more distinct failure
  signatures (shared state or order), passing on retry (a race), and flaky in one browser while
  the same test is stable in others (browser-specific).
- **Where it shows**: `GET /w/{id}/projects/{pid}/flaky-tests` (any member, read-only, 404 across
  workspaces); a Flaky test radar page per project with counts, filters, a per-test outcome
  strip, evidence, causes and next step; a badge on test cases in the project list; a flaky
  count on project cards (workspace overview); the project report's flaky list, finding and
  exports now use the same detector, so there is one definition of "flaky" in the product.
- **No model.** Everything is deterministic and unit-tested with hand-worked numbers.

## Consequences

- Detection works for manual testers and imported automation alike, and separates flaky from
  failing. Every number can be checked by hand from the timeline shown.
- Quarantine is a recommendation, not a state: there is no quarantine flag that excludes a test
  from pass rates yet. Adding one needs a column and a migration and a decision on how reports
  treat quarantined tests (technical debt).
- Imported results are not linked to manual test cases (M17 debt), so a test run both manually
  and by Playwright has two histories.
- Each overview request runs one extra narrow query per project with runs. Fine at MVP sizes;
  large workspaces need caching or summary tables like the rest of the reports.
- Build labels are free text; a team that never sets them gets no same-build signal, only retry
  and flip.
