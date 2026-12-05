# Implementation status

Statuses: **Not started**, **In progress**, **Implemented** (code exists), **Tested**
(automated tests pass), **Verified** (tests pass in CI on `main` and behaviour was checked by
running it), **Blocked**. Code existing is never enough for "Tested".

Last updated: 2026-12-05

## Foundation

| Feature | Status | Evidence |
| --- | --- | --- |
| Monorepo, uv workspace, pnpm frontend stub | Verified | PR #1, CI green |
| Boundary contracts (import-linter) | Verified | PR #1; violation shown failing in CI (PR #3 notes) |
| CI: lint, types, tests, build, compose check | Verified | PR #1 |
| FastAPI app factory, settings | Verified | PR #2, uvicorn run + health curl |
| Async SQLAlchemy session, Alembic baseline | Verified | PR #2, CI upgrade/downgrade/check |
| Error shape, request id, JSON logs | Verified | PR #2, unit tests |
| Health endpoint with DB ping | Verified | PR #2, integration tests |
| ModelProvider contract, FakeProvider | Tested | M3 unit tests |

## PRD acceptance criteria

| # | Criterion | Status | Milestone |
| --- | --- | --- | --- |
| 1 | Register and log in | Not started | M4 |
| 2 | Native FORGE engine without an external API | Not started | M10 |
| 3 | Conversational context | Not started | M9 |
| 4 | Retrieve relevant QA knowledge | Not started | M11 |
| 5 | Connect an external AI provider | In progress (contract only) | M14 |
| 6 | Agent plans and executes an approved task | Not started | M15 |
| 7 | Create QA projects and test cases | Not started | M6 |
| 8 | Record and verify defects | Not started | M17 |
| 9 | Import Playwright results | Not started (design agreed) | M18 |
| 10 | Installable PWA | Not started | M7 |
