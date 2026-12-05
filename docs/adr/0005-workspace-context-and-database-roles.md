# ADR 0005: Workspace context and two database roles

- Status: Accepted
- Date: 2026-12-05
- Implements: MVP ADR-003 (tenancy)

## Context

MVP ADR-003 requires workspace tenancy enforced twice: in application code and by Postgres
row-level security (RLS). RLS policies read a per-transaction setting, and table owners bypass
RLS, so the API must not connect as the role that owns the tables.

## Decision

1. **Routes:** tenant routes live under `/api/v1/w/{workspace_id}/...`. The `WorkspaceCtx`
   dependency loads the caller's membership; no membership gives 404 (never 403), so a
   non-member cannot learn that a workspace exists. `OwnerCtx` adds an Owner check (403).
2. **Roles:** Owner and Member. Owners rename the workspace and manage members; Members use it
   and may leave. A workspace always keeps at least one Owner.
3. **Personal workspace:** registration creates "<name>'s workspace" with the user as Owner.
4. **Members:** Owners add existing accounts by email. Email invitations wait for an approved
   email provider.
5. **RLS setting:** `set_workspace()` calls `set_config('app.workspace_id', ..., true)` for the
   current transaction, and a SQLAlchemy `after_begin` listener re-applies it to every later
   transaction in the same session, because services commit and a new transaction follows.
6. **Two roles:** migrations run as the owner (`MIGRATION_DATABASE_URL`); the API runs as
   `forge_app` (`DATABASE_URL`), which owns nothing, has no `BYPASSRLS`, and only has
   SELECT/INSERT/UPDATE/DELETE through default privileges. `backend/scripts/db/create_app_role.sql`
   creates it; Docker Compose and CI run it automatically.
7. **Identity tables are not under RLS.** `app_users`, `app_sessions`, `app_workspaces` and
   `app_memberships` are read across workspaces by design (login, "my workspaces"). RLS covers
   workspace-owned data tables (`tf_`, `core_`), starting in M6.
8. **Isolation harness:** every route under `/w/{workspace_id}` must have a case in
   `tests/integration/test_isolation.py`; a meta-test fails when a route has none.

## Consequences

- A forgotten repository filter in a `tf_` table is caught by RLS (from M6) and by the harness.
- A missing setting makes RLS return no rows, which fails closed but can confuse debugging.
- Local setup has two connection strings. Single-role setups still work (RLS then only applies
  if the owner role is configured with `FORCE ROW LEVEL SECURITY`).

## Alternatives considered

- **`SET LOCAL` once per request:** lost after the first commit in a request.
- **Connecting per workspace role:** many roles and pools; no benefit at this size.
