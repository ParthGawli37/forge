# Test results

The latest results per milestone, newest first. CI on GitHub is the authority; local runs are
noted as such.

| Date | Milestone | Backend | Frontend | Other | Where |
| --- | --- | --- | --- | --- | --- |
| 2026-12-05 | M20 | 526 passed (79 role-matrix cases, 2 limit tests, 8 SSRF tests, version-table privilege check) | 76 passed | Playwright 150 passed; pip-audit: no known vulnerabilities; pnpm audit: 0 after overrides (was 4 moderate, build-time only) | Local |
| 2026-12-05 | M19 | 437 passed (6 report unit, 2 integration; isolation +3 routes) | 76 passed (1 new: report page; project cards show defects and last pass rate) | Playwright 150 passed (import journey now checks the report and downloads the PDF; report page x 5 viewports) | Local |
| 2026-12-05 | M18 | 424 passed (14 learning unit, 2 integration; isolation +4 routes) | 75 passed (2 new: Learning Lab list, submit with feedback) | Playwright 145 passed (new: fail a mission, then pass it for 25 XP; two pages x 5 viewports) | Local |
| 2026-12-05 | M17 | 404 passed (17 parser unit incl. a Hypothesis property, 6 import integration; isolation +2 routes) | 73 passed (2 new: import form, draft review) | Playwright 134 passed (new: import the real report, approve one draft, reject one; two pages x 5 viewports) | Local |
| 2026-12-05 | M16 | 377 passed (8 defect integration, 21 unit; isolation +10 routes) | 71 passed (6 new: defect pages and helpers) | Playwright 123 passed (new: fail a result, report the defect with triage help, attach a PNG, fix and verify; three pages x 5 viewports) | Local |
| 2026-12-05 | M15 | 328 passed (7 test-run integration, 4 unit; isolation +8 routes) | 65 passed (4 new: test run pages) | Playwright 107 passed (new: run ready cases, fail with a note, pass by keyboard, complete; two pages x 5 viewports) | Local |
| 2026-12-05 | M14 | 301 passed (5 provider integration; isolation +8 routes); forge-core 66 (11 provider, secret box and network) | 61 passed after merging M10e (2 new: models page) | Playwright 96 passed (new: connect a fake OpenAI-compatible model, check, try, assistant answer labelled; models page x 5 viewports) | Local |
| 2026-12-05 | M10e | not changed | 59 passed after merging M13c (new: dashboard shows server XP, streak and badge progress and celebrates once; achievement helpers. Removed: browser XP, level and visit-streak tests, now covered by backend progress tests) | Playwright 90 passed after merging M13c (activity journey caught a stale cached /progress; fixed by refetching on mount) | Local |
| 2026-12-05 | M13c | 281 passed (15 transfer unit; 4 transfer integration; isolation +3 upload routes) | 61 passed (1 new: import and export page) | Playwright 90 passed (new: import and download journey; page x 5 viewports) | Local |
| 2026-12-05 | M13b | 256 passed (5 progress unit; 6 activity integration; isolation +7 routes, new cross-workspace activity test); forge-core 63 passed | 60 passed after rebasing on M10d (2 new: activity page, helpers) | Playwright 84 passed (new: activity journey; activity page x 5 viewports) | Local |
| 2026-12-05 | M10d | not changed | 58 passed (new: tilt maths, 8 insight generator tests, 3 achievement tests, radial menu, HUD toggle persistence, generated chart on the dashboard); lint, types ok | Playwright 78 passed after merging M12, DL0 and M13 (new: radial quick actions fit and close at 5 viewports) | Local |
| 2026-12-05 | DL0 follow-up (design only) | not changed | not changed | Documentation only | CI |
| 2026-12-05 | DL0 (design only) | not changed | not changed | Documentation only; no code, no tests added or run beyond CI | CI |
| 2026-12-05 | M13 | 229 passed (4 planner unit; 5 runtime integration incl. chat; isolation +6 routes) | 18 passed | Playwright 68 passed (new: agent run journey; runs and approval pages x 5 viewports). Intent eval 95.1% (98/103) | Local |
| 2026-12-05 | M12 | 211 passed (18 technique unit, 8 design-skill, 3 API integration) | 17 passed | Playwright 57 passed (new: test-design journey; page at 5 viewports). Intent eval 95.0% (96/101) | Local |
| 2026-12-05 | M11 | 182 passed (11 new knowledge integration and unit; 16 new core unit) | 15 passed (4 new: knowledge page, safe Markdown) | Playwright 51 passed (new: knowledge journey; 3 knowledge pages x 5 viewports). Intent eval 94.4% (85/90; new ask_knowledge 10/10). Retrieval top-3 97.5% (39/40), top-1 90% | Local |
| 2026-12-05 | M10c | not changed | 44 passed (27 new: stats, projection, fuzzy, capture, dashboard, palette, editor feedback); lint, types ok | Playwright 62 passed after rebasing on M11 and M12: journeys, every page x 5 viewports incl. mission control, knowledge and test design (Postgres 16 locally) | Local |
| 2026-12-05 | M10b | not changed | 11 passed | Playwright 35 passed: 4 journeys + 6 pages x 5 viewports (overflow, navigation, touch targets) | Local |
| 2026-12-05 | M10 | 155 passed (6 NLU unit, 3 eval-gate tests, 2 QA assistant integration) | not changed | Intent eval 95.0% (76/80) on held-out sentences; gate 90% | Local |
| 2026-12-05 | M9 | 144 passed (34 core unit incl. 25 engine; 5 assistant integration; isolation matrix now 27 routes x 2; RLS meta-test over every workspace table) | 11 passed | Playwright 4 passed, twice (new: context across turns, memory across conversations) | Local |
| 2026-12-05 | M8 | 23 unit pass (5 new: security headers on success, 404, CSRF 403; HSTS only in production; docs without CSP) | 10 passed; lint, types, build ok | Playwright 3 passed against uvicorn + Postgres + built PWA: journey, cross-user isolation (UI and API 404), CSP + manifest + service worker | Local |
| 2026-12-05 | M7 | 98 passed (not changed) | 10 passed (auth guard, login, editor, client CSRF and errors, query keys); lint, types, build ok | Chromium against uvicorn + Postgres: register, create project, suite, case with steps, filter, edit, logout; no page errors; service worker registered | Local |
| 2026-12-05 | M6 | 98 passed (37 new: TESTFORGE CRUD, 2 x 20-route isolation matrix, RLS at the database level) | not changed | — | Local |
| 2026-12-05 | M5 | 61 passed (18 new: workspaces, roles, isolation matrix, route meta-test, RLS setting, runtime role owns nothing); run 3 times | not changed | Migrations as owner, tests as `forge_app` | Local |
| 2026-12-05 | M4 | 43 passed (21 new: auth integration and security unit); mypy clean; 3 contracts kept; migrations up/down/check | not changed | curl: register 201, me 200, logout 204, me 401, POST without CSRF header 403 | Local |
| 2026-12-05 | M3 | 22 passed; mypy clean; 3 import contracts kept | 1 passed; build ok | Boundary violation makes CI fail (shown) | Local, then CI on PR #3 |
| 2026-12-05 | M2 | 14 passed; migrations upgrade/downgrade/check | 1 passed | uvicorn + curl /health 200 | CI on PR #2 |
| 2026-12-05 | M1 | 2 passed; 2 contracts kept | 1 passed | compose config valid | CI on PR #1 |
