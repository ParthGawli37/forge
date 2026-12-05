# Implementation status

Statuses: **Not started**, **In progress**, **Implemented** (code exists), **Tested**
(automated tests pass), **Verified** (tests pass in CI on `main` and behaviour was checked by
running it), **Blocked**. Code existing is never enough for "Tested".

Last updated: 2026-12-05

## Foundation

| Feature | Status | Evidence |
| --- | --- | --- |
| Monorepo, uv workspace, pnpm frontend stub | Verified | PR #1, CI green |
| Boundary contracts (import-linter) | Verified | Violation shown failing CI at the boundaries step (draft PR #3, closed) |
| CI: lint, types, tests, build, compose check | Verified | PR #1 |
| FastAPI app factory, settings | Verified | PR #2, uvicorn run + health curl |
| Async SQLAlchemy session, Alembic baseline | Verified | PR #2, CI upgrade/downgrade/check |
| Error shape, request id, JSON logs | Verified | PR #2, unit tests |
| Health endpoint with DB ping | Verified | PR #2, integration tests |
| ModelProvider contract, FakeProvider | Tested | M3 unit tests |
| Three-package layout with layers contract | Tested | M3; all three contracts checked both ways locally |
| Users, sessions, Argon2id, cookie auth | Verified | M4, CI green on main |
| CSRF header middleware | Verified | M4 |
| Login and register rate limits | Verified | M4 |
| Per-test transaction rollback | Verified | M4 conftest, CI |
| Workspaces, memberships, personal workspace on register | Verified | M5 |
| Owner/Member permissions, last-Owner guard | Verified | M5 |
| Workspace context (404 for non-members) and isolation harness with route meta-test | Verified | M5 |
| RLS setting per transaction; non-owner runtime role | Verified | M5 |
| RLS policies on `tf_projects`, `tf_suites`, `tf_test_cases` | Tested | M6: unfiltered query, no setting, cross-workspace insert |
| Projects, suites, test cases API | Tested | M6 |
| Domain errors in FORGE CORE mapped to HTTP by the app | Tested | M6 |

## PRD acceptance criteria

| # | Criterion | Status | Milestone |
| --- | --- | --- | --- |
| 1 | Register and log in | Verified (M4 merged with green CI; register, me, logout checked with curl against uvicorn) | M4 |
| 2 | Native FORGE engine without an external API (as defined in MVP ADR-001) | Not started | M10–M13 |
| 3 | Conversational context | Not started | M9 |
| 4 | Retrieve relevant QA knowledge | Not started | M11 |
| 5 | Connect an external AI provider | In progress (contract only) | M14 |
| 6 | Agent plans and executes an approved task | Not started | M13, M17 |
| 7 | Create QA projects and test cases | Tested (API; M6: CRUD, suites, steps, filters, pagination, isolation) | M6, screens in M7 |
| 8 | Record and verify defects | Not started | M16 |
| 9 | Import Playwright results | Not started (design agreed) | M17 |
| 10 | Installable PWA | Not started | M7 |
