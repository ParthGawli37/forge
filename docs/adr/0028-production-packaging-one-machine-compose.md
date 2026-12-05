# ADR 0028: Production packaging as one-machine Docker Compose behind Caddy

- Status: Accepted
- Date: 2026-12-05

## Context

M21: production Docker images, configuration and a deployment guide, with no hosting. The SAD
plans a hosted frontend, a hosted backend, managed PostgreSQL and an optional local model. The
budget is under about $25 a month, and every spend needs approval. The first user is a single
tester, and the product must still be multi-user.

## Decision

- **Two images:**
  - `forge-api` (`backend/Dockerfile`): a multi-stage build with uv. It installs from
    `uv.lock` without dev dependencies and runs as non-root user 10001. It has a health check
    and runs `uvicorn ... --factory --proxy-headers --no-server-header`. The same image runs
    migrations.
  - `forge-web` (`frontend/Dockerfile`): the built PWA on `caddy:2-alpine`.
- **Caddy fronts everything on one origin.** It serves the SPA with the same CSP and headers
  the e2e tests use (a Vitest drift check reads the Caddyfile). It proxies `/api/` so the
  session cookie stays first-party, and it gets HTTPS certificates automatically for a domain.
- **`compose.prod.yml`** has four services: `db`, `migrate`, `api` and `web`. Only `web`
  publishes ports. `migrate` runs as the owner role and must succeed before `api` starts. The
  API runs as the non-owner role, so RLS applies, as in development and CI.
- **Client IPs behind the proxy:** uvicorn trusts `X-Forwarded-For` only from
  `FORWARDED_ALLOW_IPS`. The image default is `127.0.0.1`. The compose file uses `*` because
  the API is reachable only from Caddy, and Caddy ignores forwarded headers from clients. This
  pays the M4 debt "client IP is the direct peer".
- **Optional build secret `ca`** adds a corporate proxy's CA certificate during dependency
  downloads. It is never baked into the image.
- **CI builds both images, starts the stack from an empty database and runs
  `scripts/smoke-prod.sh`.** The script found two real bugs while it was being written: the
  app is a factory, and HEAD isn't allowed on GET routes, which was a script bug.
- **The hosting recommendation is one small VPS**, compared in DEPLOYMENT_GUIDE. Nothing is
  provisioned.

## Consequences

- One machine is a single point of failure. That's acceptable for a pilot: there are nightly
  backups and the restore steps are documented. Scaling out needs the shared rate limiters
  (technical debt) and a managed database.
- Self-hosting puts OS updates and backups on the operator.
- The same compose file runs in CI, so "works in CI" means "works on the server", apart from
  DNS and TLS.
