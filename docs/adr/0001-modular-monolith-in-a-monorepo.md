# ADR 0001: Modular monolith in a monorepo

- Status: Accepted
- Date: 2026-12-05

## Context

The architecture document describes FORGE as five layers (presentation, application backend,
FORGE CORE, agent runtime, integrations) in a service-oriented design. FORGE CORE must stay
independent of TESTFORGE so it can later power other products such as ULTRON.

The project has one developer, no users yet, and a goal of low running cost. Separate services
would need their own deployment, network calls, authentication between services and monitoring
before there is any load that justifies them.

## Decision

1. Build **one deployable backend** (`forge_app`) containing the platform services and TESTFORGE
   as internal modules.
2. Keep **FORGE CORE as a separate Python package** (`forge-core`) in the same repository, with
   no dependency on `forge_app`.
3. Enforce the boundaries with **import-linter** contracts in pre-commit and CI, not by
   convention:
   - `forge_core` must not import `forge_app`.
   - `forge_app.platform` must not import `forge_app.testforge`.

   Update (M3): the MVP scope ADR-002 split TESTFORGE into its own top-level package. The
   contracts are now a layers rule (`forge_app` → `testforge` → `forge_core`) plus bans on web
   frameworks in the lower two. See `backend/.importlinter`.
4. Keep backend, frontend and docs in **one repository**, so a change to the API and the UI that
   uses it lands in one pull request and one CI run.
5. Use **uv workspaces** for Python and **pnpm** for the frontend.

## Consequences

- One process to run, deploy and debug; one database.
- A module can be extracted into a service later. Because its imports are already restricted,
  extraction means replacing function calls with network calls, not untangling dependencies.
- `forge-core` can be published or moved to its own repository without code changes.
- Boundary rules only cover what the contracts state. New products or modules need new
  contracts added to `backend/.importlinter`.
- A monorepo CI runs both stacks on every change. Path filters can be added if this becomes slow.

## Alternatives considered

- **Services from day one**, as in the architecture document: rejected for now on cost and
  operational complexity.
- **Separate repositories** for core, backend and frontend: rejected because cross-cutting
  changes would need coordinated releases.
- **Boundaries by convention only**: rejected because nothing would stop a stray import.
