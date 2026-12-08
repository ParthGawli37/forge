# ADR 0034: ALIE is an independent, in-process locator engine package

- Status: Accepted
- Date: 2026-12-08

## Context

Parth asked (8 Dec 2026) for ALIE, an Adaptive Locator Intelligence Engine: it recovers broken
UI locators in Selenium first, then Playwright, Appium and desktop tests, explains its
confidence, validates every replacement, refuses when unsure, learns from history, works with
no AI key and becomes "an independently executable testing intelligence product". The audit in
[docs/design/alie.md](../design/alie.md) found no existing self-healing code, a three-layer
modular monolith (`forge_app` -> `testforge` -> `forge_core`) built around a FastAPI server and
Postgres, and a provider abstraction tied to workspace-scoped, database-stored keys.

Healing has to happen where the automation driver lives: inside the tester's own test process,
on a laptop or a CI runner, often with no FORGE server reachable.

## Decision

1. **A fourth, independent package**, `backend/packages/alie` (import name `alie`), a uv
   workspace member beside `forge-core`. It does not import `forge_core`, `testforge`,
   `forge_app`, any web framework or SQLAlchemy. `testforge` may import `alie` later to read its
   reports; nothing imports in the other direction. Import contracts enforce this.
2. **Framework-free core.** Selenium, Playwright, Appium and desktop drivers are imported only
   under `alie.adapters.*`, each behind an optional extra. The core works on a normalized
   `ElementSnapshot` and an `AutomationAdapter` protocol, and ships a reusable adapter contract
   test suite that every adapter must pass.
3. **Runs in the test process.** Decisions are local; no server round trip per failed `find`.
4. **Local persistence through a `HistoryStore` protocol**, first implemented with the standard
   library's SQLite (AL5). This departs from "Postgres only" for the test-side library only; data
   imported into FORGE lands in Postgres `tf_` tables with RLS.
5. **AI is an optional, bounded advisor** behind ALIE's own small `Reasoner` protocol with one
   OpenAI-compatible client, configured from environment variables. It never raises a candidate
   into automatic healing on its own, and any failure falls back to the deterministic verdict.
   Inside FORGE, `testforge` can adapt a `forge_core` `ModelProvider` to `Reasoner`.
6. **Never edits test source.** Accepted replacements are stored overrides with the original
   kept, and can be rolled back.
7. **Scores are "match scores"**, weighted similarities with a breakdown, never called
   probabilities. The mission's bands (95/80/60) are the initial configuration, plus an ambiguity
   margin and an always-ask rule for destructive actions; the benchmark revisits them.

## Consequences

- ALIE can be built, tested and later published on its own; the FORGE app is unaffected.
- Two persistence technologies exist in the repository (Postgres for the app, SQLite for the
  library). They never share code or schema; the import path is a versioned JSON report.
- Some ideas are implemented twice in small form (provider request and error types, network
  rules for AI endpoints) instead of imported. That is deliberate: it keeps ALIE installable in
  a test environment without SQLAlchemy, cryptography or a database.
- `requires-python >=3.13,<3.14` at first, exactly what CI and the lock file cover; widening it
  in either direction needs a CI matrix (AL15).

## Alternatives considered

- **ALIE inside `testforge`.** Rejected: ties a library that runs in test processes to the
  server's database, settings and dependencies, and contradicts "independently executable".
- **ALIE inside `forge_core`.** Rejected for the same reason; `forge_core` owns tables and a
  database session.
- **A healing service in the FORGE server called over HTTP.** Rejected for now: network latency
  and availability on every failed lookup, and test runs would depend on a hosted server. It can
  be added later as a remote store or analysis service behind the same protocols.
- **Separate microservices per component** (matching, confidence, validation). Rejected: they
  run within milliseconds of each other in one process; services would add failure modes and no
  benefit.
