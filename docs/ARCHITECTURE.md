# FORGE architecture

How the pieces fit today (after M8). Decisions and their reasons are in
[`ARCHITECTURE_DECISIONS.md`](ARCHITECTURE_DECISIONS.md); this page is the map.

## System

```mermaid
flowchart LR
  subgraph Browser
    SPA["React PWA<br/>TanStack Query, typed client"]
    SW["Service worker<br/>app shell only"]
  end
  subgraph Backend["FastAPI (one process)"]
    MW["Middleware<br/>request id, security headers, CSRF"]
    APP["forge_app<br/>routers, auth, workspaces, settings"]
    TF["testforge<br/>QA domain services"]
    CORE["forge_core<br/>errors, DB base, provider contract"]
  end
  PG[("PostgreSQL<br/>RLS on workspace tables")]
  SPA -- "/api/v1, session cookie + x-forge-csrf" --> MW --> APP --> TF --> CORE
  APP --> PG
  TF --> PG
  SW -. "precached JS/CSS/HTML" .- SPA
```

## Packages and the one-way rule

| Package | Owns | May import |
| --- | --- | --- |
| `forge_core` | Product-independent intelligence and agent harness: errors, SQLAlchemy `Base`, provider contract, native engine, conversation and memory, knowledge base (storage and search); later runtime | SQLAlchemy, stdlib |
| `testforge` | QA domain: projects, suites, test cases; later runs, defects, imports | `forge_core` |
| `forge_app` | Composition root: HTTP routers, auth, workspaces, settings, middleware | both |

| `alie` | ALIE, the Adaptive Locator Intelligence Engine: an independent library that runs in the tester's test process (normalized element model, adapter contract, later healing). See [design/alie.md](design/alie.md), ADR 0034 | stdlib only; adapters import their framework behind optional extras |

`import-linter` enforces the layers contract and keeps web frameworks out of `forge_core` and
`testforge`. Two more contracts keep `alie` independent of the other three packages, and keep
its core (`model`, `kinds`, `locators`, `adapter`) free of automation frameworks. Tables are prefixed `core_`, `tf_` and `app_`.

## A request, end to end

1. The SPA calls `api.POST('/api/v1/w/{workspace_id}/projects', ...)`; types come from the
   backend's OpenAPI schema. The browser sends the httpOnly `forge_session` cookie; the client
   adds `x-forge-csrf: 1`.
2. `RequestContextMiddleware` assigns a request id and logs one JSON line;
   `SecurityHeadersMiddleware` adds nosniff, no-frame, `no-store` and a deny-all CSP to the
   response; `CsrfHeaderMiddleware` rejects unsafe requests without the header (403).
3. `CurrentUser` resolves the session (SHA-256 of the token, looked up in `app_sessions`).
4. `WorkspaceCtx` checks membership (404 if none) and runs
   `set_config('app.workspace_id', ..., true)` for the transaction.
5. The router calls `testforge.service`, which filters by `workspace_id`, checks domain rules and
   commits. Postgres RLS and composite foreign keys refuse anything that slips past.
6. Domain errors from `forge_core.errors` become `{"error": {"code", "message"}}` with 404, 409
   or 422.

## Tenancy: four independent layers

1. **Route context:** `/w/{workspace_id}` plus a membership check; non-members get 404.
2. **Repository filtering:** every service query includes `workspace_id`.
3. **Database:** RLS policy `workspace_isolation` (USING and WITH CHECK) and the API connecting
   as a non-owner role (`forge_app`, NOBYPASSRLS); composite FKs `(workspace_id, parent_id)`.
4. **Client cache:** every workspace query key starts with `['w', workspaceId]`; logout clears it;
   the service worker never caches `/api/`.

## Security controls

| Threat | Control | Where |
| --- | --- | --- |
| Password theft from the DB | Argon2id | `platform/auth/security.py` |
| Session theft by XSS | httpOnly cookie; strict SPA CSP (no inline script, no third parties) | auth router; `vite.config.ts` and the host |
| CSRF | SameSite=Lax plus a required custom header | `platform/csrf.py` |
| Brute force | Sliding-window limits on login and register | `platform/ratelimit.py` |
| Cross-tenant access | The four layers above | see Tenancy |
| Clickjacking, sniffing, caching private data | Security headers on every API response | `platform/security_headers.py` |
| Leaking secrets | Settings from the environment only; no tokens or emails in logs | `settings.py`, observability |

## Testing pyramid

| Level | Tool | What it proves |
| --- | --- | --- |
| Unit | pytest, Vitest | Pure logic: hashing, settings, errors, headers, query keys, client |
| Integration | pytest + real Postgres in a rolled-back transaction | Every route, auth, roles, RLS as the runtime role, a 20-route isolation matrix |
| Component | Vitest + Testing Library | Pages with the real route table and a strict fetch stub |
| End to end | Playwright against uvicorn + Postgres + built PWA | The user journey, isolation in the browser, CSP, installability |
| Architecture | import-linter | The package dependency rule |
