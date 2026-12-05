# Deployment guide

Status: **local development only.** Nothing is deployed. Public deployment needs Parth's approval.

## Local development

See the [README](../README.md): Docker Compose runs Postgres 18; the backend runs with uvicorn;
the frontend with Vite.

## Configuration

| Variable | Required | Example | Notes |
| --- | --- | --- | --- |
| `DATABASE_URL` | Yes | `postgresql+asyncpg://user:pass@host:5432/forge` | Must use the asyncpg driver |
| `ENVIRONMENT` | No | `local`, `test`, `production` | `production` hides the interactive API docs |
| `LOG_LEVEL` | No | `INFO` | |

Secrets come only from the environment. Nothing secret is committed or sent to the frontend.

## Production (to be written in M21)

Planned shape from the SAD: hosted frontend, hosted backend, managed PostgreSQL, optional local
model (Ollama). Hosting options and costs will be compared before anything is provisioned.
