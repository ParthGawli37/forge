# ADR 0026: Project reports computed from stored data by pure functions

- Status: Accepted
- Date: 2026-12-05

## Context

FR-06 lists "reports and analytics". The roadmap's M19 asks for dashboard counts and simple
reports. UX principle: every chart and number uses real data. Parth asked in M13c for exports
in Excel, PDF and Word, with reports included later.

## Decision

- **Compute reports on request, from the tables that already exist.** There are no snapshot
  tables or background jobs. The service loads narrow rows, and pure functions in
  `testforge/reports/metrics.py` compute every number:
  - **Cases:** active cases (deprecated left out), ready, draft, complete, readiness, ready
    but never run, and the latest executed result per case.
  - **Run trend:** the last 10 completed runs. Pass rate is passed / (passed + failed +
    blocked), the same rule as M15.
  - **Defects:**
    - Draft defects are left out.
    - Active defects are counted by severity.
    - Opened and closed are counted per week for 8 weeks, with weeks starting Monday in the
      user's time zone.
    - Median days to close counts only defects that are closed, not rejected.
    - Reopen rate is defects reopened at least once over defects ever fixed.
  - **Flaky tests:** titles flaky in the last 20 runs, counted per browser result. (Replaced
    by the detector in ADR 0029 on 6 Dec 2026.)
- **Findings come from fixed rules**, most urgent first, and each one names its evidence:
  - critical defects open
  - the pass rate moved by 10 points or more between the last two runs
  - ready cases never run
  - the most flaky test
  - a reopen rate of 20% or more (at least 2 reopened)
  - incomplete cases

  There is no model involved, and the wording never claims more than the data shows.
- **Exports:** `GET .../report/export?format=xlsx|pdf|docx`. The report is first turned into
  format-neutral sections, so all three formats carry the same numbers. Spreadsheet cells use
  the formula-injection guard from the test-case export.
- **Workspace overview:** `GET /w/{id}/reports/overview` returns one row per project: active and
  ready cases, active and critical defects, and the latest pass rate. Project cards on the
  dashboard and the Projects page show it.

## Consequences

- Numbers are always current and simple to verify. Each request runs about six grouped
  queries per project. That's fine for MVP data sizes. Large workspaces may need summary
  tables or caching later (technical debt).
- History depends on what is stored. Deleting a run removes it from the trend, and there's no
  point-in-time report.
- The report page is structural: tables, lists and meters. The redesign style can add charts
  over the same API.
