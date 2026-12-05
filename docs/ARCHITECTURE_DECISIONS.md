# Architecture decisions

Full records live in [`adr/`](adr/). This page is the index and the log of departures from
the PRD and System Architecture Document (SAD).

| ADR | Decision | Status |
| --- | --- | --- |
| [0001](adr/0001-modular-monolith-in-a-monorepo.md) | Modular monolith in a monorepo; boundaries enforced by import-linter | Accepted |
| [0002](adr/0002-async-sqlalchemy-and-explicit-commits.md) | Async SQLAlchemy, Alembic, explicit commits | Accepted |
| [0003](adr/0003-provider-contract-in-forge-core.md) | Provider-neutral ModelProvider contract inside FORGE CORE | Accepted |

## Departures from the source documents

| Source says | We do | Why | Recorded in |
| --- | --- | --- | --- |
| SAD: service-oriented | One backend with enforced modules | Cost and simplicity; extraction stays cheap | ADR 0001 |
| SAD: SQLite development fallback | Postgres everywhere | Dialect drift hides bugs | ADR 0001 |
| PRD: enterprise multi-tenancy out of scope | Simple workspace tenancy from day one | Retrofitting tenant ids is costly | Plan doc; ADR due in M5 |
| PRD: role-based access control | Three workspace roles (owner, editor, viewer) | Enough for MVP; matrix later | ADR due in M5 |
