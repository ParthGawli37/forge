# ADR 0002: Async SQLAlchemy with explicit commits

- Status: Accepted
- Date: 2026-12-05

## Context

The backend needs an ORM, migrations and a clear rule for when data is written. Later
features (LLM calls, streaming responses, WebSockets for agent status) are I/O-bound and
benefit from async request handling.

## Decision

1. **SQLAlchemy 2.x in async mode with the asyncpg driver**, and **Alembic** for migrations.
2. **One engine per process**, created in the FastAPI lifespan and disposed at shutdown.
3. **One session per request** through the `get_session` dependency.
4. **Services commit explicitly.** Anything not committed is rolled back when the request
   ends. There is no auto-commit at the end of a request.
5. `expire_on_commit=False`, so committed objects can still be read without lazy loads,
   which async SQLAlchemy forbids.
6. A **naming convention** for constraints on `Base.metadata`, so Alembic can find and alter
   them later.
7. `DATABASE_URL` is read only from the environment. `alembic.ini` holds no credentials.
8. CI applies migrations from empty, rolls them all back, re-applies them, and runs
   `alembic check` to fail on any drift between models and migrations.

## Consequences

- Every database call is `await`ed. Forgetting an `await` is caught by mypy in strict mode.
- Relationships must be loaded explicitly (`selectinload`), because lazy loading raises in
  async code. This is a common early stumbling block.
- Explicit commits make it obvious where a write happens, at the cost of one more line per
  write path.

## Alternatives considered

- **Sync SQLAlchemy**: simpler to learn, and FastAPI runs sync handlers in a thread pool.
  Rejected because streaming and WebSockets are on the roadmap. If async costs more than two
  days of debugging during the skeleton, revisit this in a new ADR.
- **SQLModel**: thinner documentation for edge cases and a second layer to understand.
- **Commit automatically at the end of each request**: hides where writes happen and
  commits work from a handler that meant only to read.
