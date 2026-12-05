# FORGE: instructions for Claude

FORGE CORE (product-independent intelligence and agent harness) plus TESTFORGE (QA product).
The PRD and System Architecture Document are the source of truth; departures are logged in
`docs/ARCHITECTURE_DECISIONS.md`.

## Rules

- Dependencies point one way: `forge_app` → `testforge` → `forge_core`. `forge_core` and
  `testforge` never import a web framework. import-linter enforces this; never weaken a contract.
- MVP scope ADRs (native engine, modular monolith, tenancy) govern; see
  `docs/ARCHITECTURE_DECISIONS.md`. Tables are prefixed `core_`, `tf_`, `app_`.
- Every workspace-owned table has `workspace_id`; queries are scoped by the repository layer and
  by Postgres RLS. Cross-workspace access returns 404.
- Secrets only from environment variables. Never log passwords, tokens, API keys or emails.
- Services commit explicitly. Routers never run queries.
- New models must be imported in `backend/src/forge_app/models.py`; every schema change ships
  with a reviewed Alembic migration.
- Tests alongside code. Never skip, disable or weaken a test to get green.
- One milestone per PR. Update `docs/IMPLEMENTATION_STATUS.md`, `docs/TEST_RESULTS.md`,
  `docs/DAILY_PROGRESS.md` and `docs/LEARNING_NOTES.md` in the same PR. New decisions get an ADR.
- UI work follows `docs/UX_PRINCIPLES.md` (persistent): engaging and futuristic, never at the cost of
  usability, accessibility, accuracy or professional credibility. Every chart and XP point uses real data.
- A feature is "Tested" only when automated tests pass, "Verified" only when CI is green on
  `main` and it was exercised by running it.

## Commands (from `backend/`)

```bash
uv run ruff check . && uv run ruff format --check .
uv run mypy
uv run lint-imports
uv run alembic upgrade head && uv run alembic check
uv run pytest
```

Frontend (from `frontend/`): `pnpm lint && pnpm typecheck && pnpm test && pnpm build`.
