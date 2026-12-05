# Master roadmap

The PRD and the System Architecture Document are the source of truth. This roadmap orders
the work; [IMPLEMENTATION_STATUS.md](IMPLEMENTATION_STATUS.md) records where each feature stands.

Each milestone is one pull request that leaves `main` green.

## Phase 1–2: requirements and engineering foundation

| # | Milestone | Status |
| --- | --- | --- |
| M1 | Repository, tooling, CI | Verified (PR #1) |
| M2 | Backend core: FastAPI, Postgres, Alembic, errors, logging, health | Verified (PR #2) |
| M3 | FORGE CORE package, provider contract, enforced boundaries, project docs | In progress |

## Phase 3: walking skeleton

| # | Milestone | Covers PRD |
| --- | --- | --- |
| M4 | Auth: users, cookie sessions, Argon2id, rate limiting, CSRF header | FR-01, AC 1 |
| M5 | Workspaces and tenancy (owner, editor, viewer), isolation test harness | FR-01 isolation |
| M6 | Projects and test cases CRUD with full isolation matrix | FR-06, AC 7 |
| M7 | Frontend: auth, workspace switcher, projects, test cases; PWA install | FR-10, AC 10 |
| M8 | End-to-end Playwright journey in CI, security headers, architecture doc | NFR |

## Phase 4: FORGE CORE

| # | Milestone | Covers PRD |
| --- | --- | --- |
| M9 | Conversations and messages; stateful context window | FR-02, FR-04, AC 3 |
| M10 | Native engine: intent classification, dialogue policies, response generation | FR-02, AC 2 |
| M11 | Knowledge engine: QA knowledge base, indexing, retrieval (Postgres full-text first) | FR-02, AC 4 |
| M12 | Memory engine: working, episodic, project memory; user preferences | FR-04 |
| M13 | Planning and decision engines: task decomposition, decision policies, evaluation | FR-02, FR-05 |
| M14 | Provider adapters: Anthropic, OpenAI-compatible (OpenAI, Groq, OpenRouter, NVIDIA NIM), Gemini, Ollama; encrypted BYOK keys; connection test; usage | FR-03, AC 5 |
| M15 | Agent runtime: runs, steps, tools, approvals, audit, verification | FR-05, AC 6 |

## Phase 5: TESTFORGE

| # | Milestone | Covers PRD |
| --- | --- | --- |
| M16 | Test plans, suites, execution tracking | FR-06 |
| M17 | Defects with verification workflow and evidence | FR-06, AC 8 |
| M18 | Playwright JSON report import to draft defects (design doc agreed) | FR-07, AC 9 |
| M19 | Reports and analytics | FR-06 |
| M20 | QA Learning Lab: missions, exercises, assessments, progress | FR-08 |

## Phase 6–8: reliability, deployment preparation, final review

| # | Milestone |
| --- | --- |
| M21 | Security and regression pass: authz matrix, rate limits, error paths, dependency audit |
| M22 | Production Docker images, environment configuration, deployment guide, hosting options |
| M23 | Final review: acceptance criteria check, MVP completion report, demo guide |

## Deferred beyond the MVP (from PRD section 6 and review)

Local agent (FR-09), Selenium, Appium, Postman integrations, enterprise multi-tenancy, mobile
automation, recruitment marketplace. Each is recorded in [TECHNICAL_DEBT.md](TECHNICAL_DEBT.md)
or [ARCHITECTURE_DECISIONS.md](ARCHITECTURE_DECISIONS.md) when its decision is taken.
