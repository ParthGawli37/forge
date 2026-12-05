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

Secrets come only from the environment. Nothing secret is committed or sent to the frontend.

## Production (to be written in M21)

Planned shape from the SAD: hosted frontend, hosted backend, managed PostgreSQL, optional local
model (Ollama). Hosting options and costs will be compared before anything is provisioned.
