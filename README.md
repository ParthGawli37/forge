# FORGE

FORGE CORE is a product-independent intelligence and agent harness. TESTFORGE, a QA management
platform, is the first product built on it.

The MVP is built: projects, test cases, test runs, defects, reports, a knowledge base, a learning lab
and an assistant that works without an outside AI service. Work now goes on in steps after it, such as
the local QA agent and the connector for AI tools. FORGE is not hosted anywhere: you run it on your own
computer. [Implementation status](docs/IMPLEMENTATION_STATUS.md) lists what is tested and what is not
started.

## Try it on Windows

With [Docker Desktop](https://www.docker.com/products/docker-desktop/) installed, run this from a clone
of the repository:

```bat
forge
```

It builds FORGE the first time, starts it and opens it in the browser, with no login page and reachable
only from your computer. `forge stop` stops it and `forge help` lists the other commands. The
[demo guide](docs/DEMO_GUIDE.md) shows what to look at.

## Repository layout

```text
backend/                     Python, managed by uv (a workspace with four packages)
  src/forge_app/             application layer: settings, auth, workspaces, HTTP routers
  src/testforge/             the QA product and FORGE CORE domain pack (no web code)
  packages/forge-core/       FORGE CORE, a separate package (no app, product or web imports)
  packages/forge-agent/      local QA agent: plain-language tests in a browser or an Android app
  packages/alie/             locator engine, at an early stage (no framework adapters yet)
  tests/
  .importlinter              boundary rules checked in CI
frontend/                    React + Vite + TypeScript, managed by pnpm
docs/                        guides, status and progress; docs/adr/ holds the decision records
scripts/                     Windows start script and smoke test
forge.cmd                    one-command start on Windows
docker-compose.yml           local Postgres
compose.prod.yml             the whole stack on one machine
```

These rules are enforced by [import-linter](https://import-linter.readthedocs.io/) on every commit
and in CI:

1. Dependencies point one way: `forge_app` → `testforge` → `forge_core`. FORGE CORE never imports
   TESTFORGE or the app, and TESTFORGE never imports the app.
2. `forge_core` never imports a web framework (FastAPI, Starlette, uvicorn) or app settings.
3. `testforge` never imports a web framework: the app layer owns HTTP.
4. `alie` and `forge_agent` are independent: they never import FORGE CORE, TESTFORGE, the app, a web
   framework or SQLAlchemy.
5. The core of `alie` never imports an automation framework such as Selenium or Playwright.

Tables are prefixed by owner: `core_` (FORGE CORE), `tf_` (TESTFORGE), `app_` (application layer).

## Prerequisites

| Tool | Version | Install |
| --- | --- | --- |
| Python | 3.13 | uv installs it for you |
| uv | 0.11 or newer | <https://docs.astral.sh/uv/getting-started/installation/> |
| Node.js | 22 | <https://nodejs.org/> |
| pnpm | 10 | `corepack enable` (ships with Node) |
| Docker Desktop | with WSL2 on Windows | <https://docs.docker.com/desktop/> |

**Windows:** develop inside WSL2 (Ubuntu) and keep the clone in the Linux file system
(`~/code/forge`, not `/mnt/c/...`). File watching and Docker are much faster there, and paths
match CI.

## First run

```bash
cp .env.example .env              # local-only credentials, git-ignored
docker compose up -d db           # Postgres 18 on localhost:5432 (creates the forge_app role)

cd backend
uv sync                           # creates .venv with all packages installed
uv run alembic upgrade head       # apply migrations (runs as the owner role)
uv run pytest                     # tests (integration tests need the database running)
uv run uvicorn forge_app.main:create_app --factory --reload
                                  # API on http://localhost:8000, docs at /api/docs
cd ..

cd frontend
pnpm install
pnpm dev                          # http://localhost:5173
```

Optional but recommended, so problems are caught before CI:

```bash
uv tool install pre-commit
pre-commit install
```

## Production-shaped run

`compose.prod.yml` builds the API and web images and runs Postgres, migrations, the API and
Caddy (HTTPS) on one machine. See [the deployment guide](docs/DEPLOYMENT_GUIDE.md). Nothing is
hosted; `scripts/smoke-prod.sh` checks a running stack.

## Checks (the same ones CI runs)

| Area | Command (from `backend/` or `frontend/`) |
| --- | --- |
| Python lint and format | `uv run ruff check .` and `uv run ruff format --check .` |
| Python types | `uv run mypy` |
| Architecture boundaries | `uv run lint-imports` |
| Migrations | `uv run alembic upgrade head`, `uv run alembic check` |
| Python tests | `uv run pytest` |
| Frontend lint | `pnpm lint` |
| Frontend types | `pnpm typecheck` |
| Frontend tests | `pnpm test` |
| Frontend build | `pnpm build` |
| End to end, incl. 5 screen sizes (needs Postgres and the env vars above) | `pnpm exec playwright install chromium` once, then `pnpm e2e` |

## Project documents

[MVP completion report](docs/MVP_COMPLETION_REPORT.md) · [Demo guide](docs/DEMO_GUIDE.md) · [Architecture](docs/ARCHITECTURE.md) · [Roadmap](docs/MASTER_ROADMAP.md) · [Status](docs/IMPLEMENTATION_STATUS.md) · [Decisions](docs/ARCHITECTURE_DECISIONS.md) · [Tech debt](docs/TECHNICAL_DEBT.md) · [Test results](docs/TEST_RESULTS.md) · [Progress](docs/DAILY_PROGRESS.md) · [Deployment](docs/DEPLOYMENT_GUIDE.md) · [Learning notes](docs/LEARNING_NOTES.md)

## Decisions

Each significant decision is recorded in [`docs/adr/`](docs/adr/). Start with
[ADR 0001](docs/adr/0001-modular-monolith-in-a-monorepo.md).

## How a request flows (backend)

1. `RequestContextMiddleware` assigns a request id and logs the request as one JSON line;
   `SecurityHeadersMiddleware` and `CsrfHeaderMiddleware` run next.
2. FastAPI routes it under `/api/v1` and validates the input with Pydantic.
3. The handler gets a database session from `get_session` (one per request).
4. Errors anywhere become `{"error": {"code", "message"}}` through one set of handlers.
