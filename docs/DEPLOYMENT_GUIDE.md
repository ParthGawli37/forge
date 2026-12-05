# Deployment guide

Status: **local development only.** Nothing is deployed. Public deployment needs Parth's approval.

## Local development

See the [README](../README.md): Docker Compose runs Postgres 18; the backend runs with uvicorn;
the frontend with Vite.

## Configuration

| Variable | Required | Example | Notes |
| --- | --- | --- | --- |
| `DATABASE_URL` | Yes | `postgresql+asyncpg://forge_app:pass@host:5432/forge` | The API's runtime role: must not own tables and must not have BYPASSRLS. Create it with `backend/scripts/db/create_app_role.sql` |
| `MIGRATION_DATABASE_URL` | Recommended | `postgresql+asyncpg://forge:pass@host:5432/forge` | The owner role Alembic uses; defaults to `DATABASE_URL` |
| `ENVIRONMENT` | No | `local`, `test`, `production` | `production` hides the interactive API docs |
| `LOG_LEVEL` | No | `INFO` | |
| `SESSION_COOKIE_SECURE` | No | `true` | Must stay `true` in production (HTTPS). `false` only for plain-http local development |
| `SESSION_TTL_HOURS` | No | `336` | Session lifetime (14 days) |
| `PROVIDER_KEYS_ENCRYPTION_KEY` | To save model API keys | `python -c "from forge_core.secrets import generate_key; print(generate_key())"` | AES-256 key for provider API keys (ADR 0021). Keep it secret and backed up: without it saved keys can't be used. Rotate by putting a new key first, comma-separated, and re-saving keys |
| `ALLOW_PRIVATE_PROVIDER_URLS` | No | `true` | Lets provider addresses point at this machine or a private network (Ollama, LM Studio). Defaults to true only when `ENVIRONMENT=local` |
| `REGISTER_LIMIT_PER_HOUR` | No | `10` | Sign-ups per client IP per hour. Raised only for automated end-to-end runs |

Secrets come only from the environment. Nothing secret is committed or sent to the frontend.

## Headers the frontend host must send

The API sets its own headers (`platform/security_headers.py`). Whatever serves the built SPA
must send these, defined in `frontend/vite.config.ts` (`CSP`, `SPA_HEADERS`) and checked by the
end-to-end test against `vite preview`:

- `Content-Security-Policy: default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; manifest-src 'self'; worker-src 'self'; object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'`
- `X-Content-Type-Options: nosniff`
- `Referrer-Policy: strict-origin-when-cross-origin`
- `Permissions-Policy: camera=(), microphone=(), geolocation=(), payment=()`
- `Strict-Transport-Security: max-age=63072000; includeSubDomains` (HTTPS only)

Serve `/api/` from the same origin (reverse proxy) so the session cookie stays first-party and
`connect-src 'self'` holds. `sw.js` must be served with `Cache-Control: no-cache`.

## Production (to be written in M21)

Planned shape from the SAD: hosted frontend, hosted backend, managed PostgreSQL, optional local
model (Ollama). Hosting options and costs will be compared before anything is provisioned.
