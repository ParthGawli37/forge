# Master roadmap

The PRD and the System Architecture Document are the source of truth. This roadmap orders
the work; [IMPLEMENTATION_STATUS.md](IMPLEMENTATION_STATUS.md) records where each feature stands.

Each milestone is one pull request that leaves `main` green.

## Phase 1–2: requirements and engineering foundation

| # | Milestone | Status |
| --- | --- | --- |
| M1 | Repository, tooling, CI | Verified (PR #1) |
| M2 | Backend core: FastAPI, Postgres, Alembic, errors, logging, health | Verified (PR #2) |
| M3 | Package layout (forge_core, testforge, forge_app), provider contract, enforced boundaries, project docs | Verified (PR #4) |
| M4 | Auth: users, cookie sessions, Argon2id, rate limits, CSRF header | Verified (PR #5) |
| M5 | Workspaces, Owner/Member, workspace context, RLS plumbing, isolation harness | Verified (PR #6) |
| M6 | Projects, suites, test cases with RLS policies and the full isolation matrix | Verified (PR #7) |
| M7 | Frontend and installable PWA | Verified (PR #8) |
| M8 | Playwright journey in CI, security headers, architecture map | Verified (PR #9) |
| M9 | Conversation, memory, frame dialogue state, assistant page | Verified (PR #10) |
| M10 | Understanding: entities, Naive Bayes, clarification, eval gate; first TESTFORGE skills | Verified (PR #11) |
| M10b | Responsive layout on phone, tablet, laptop and large screens, checked in CI at each size (Parth, 5 Dec 2026) | Verified (PR #13) |
| M11 | Knowledge base: 30 original QA articles, full-text search with aliases, assistant answers with citations, Knowledge page | Verified (PR #14) |
| M12 | Test-design techniques (BVA, partitions, pairwise, decision tables, risk) as pure functions, assistant skills, API and a Test design page | In progress |
| M10c | Control-center UI: mission control, 3D chart, missions and XP, command palette, quick bug capture (Parth, 5 Dec 2026) | In progress |

## Phase 3: walking skeleton

| # | Milestone | Covers PRD |
| --- | --- | --- |
| M4 | Auth: users, cookie sessions, Argon2id, rate limiting, CSRF header, per-test DB rollback | FR-01, AC 1 |
| M5 | Workspaces and tenancy (Owner, Member), `/w/{id}` routes, repository scoping, Postgres RLS with a non-owner role, isolation harness | FR-01 isolation |
| M6 | Projects, suites and test cases CRUD with the full isolation matrix | FR-06, AC 7 |
| M7 | Frontend: auth, workspace switcher, projects, test cases; PWA install | FR-10, AC 10 |
| M8 | End-to-end Playwright journey in CI, security headers, architecture doc | NFR |

## Phase 4: FORGE CORE (native pipeline from MVP ADR-001)

| # | Milestone | Covers PRD |
| --- | --- | --- |
| M9 | Conversation and memory: `core_` conversations, messages, preferences; frame-based dialogue state | FR-02, FR-04, AC 3 |
| M10 | Understanding: normaliser, entity extraction, rule-first intent classifier plus hand-written Naive Bayes, confidence threshold and clarifying questions; labelled eval set gating CI at 90% | FR-02, AC 2 |
| M11 | Knowledge: original QA articles (30 now, about 60 planned), chunking, Postgres full-text search with synonyms, citations | FR-02, AC 4 |
| M12 | Reasoning and TESTFORGE pack tools: boundary values, equivalence classes, pairwise (IPOG), decision tables, risk scoring (defect triage moves to M16; the rule-engine need is covered by the engine policy and M13 preconditions, ADR 0015) | FR-02 |
| M13 | Planning and runtime: HTN-lite planner, tool registry with permission levels, runs, steps, approvals, audit, postcondition verification, response templates | FR-05, AC 6 |
| M14 | Providers: OpenAI-compatible adapter (OpenAI, Groq, OpenRouter, NVIDIA NIM, Ollama, Gemini compatible endpoint) plus Anthropic; workspace keys encrypted, Owner-managed; connection test; usage log; routing native vs model | FR-03, AC 5 |

## Phase 5: TESTFORGE

| # | Milestone | Covers PRD |
| --- | --- | --- |
| M15 | Test runs with pass, fail, blocked results; execution tracking | FR-06 |
| M16 | Defects with status, severity, verification; evidence files | FR-06, AC 8 |
| M17 | Playwright JSON report import to draft defects with approval (design doc agreed) | FR-07, AC 6, AC 9 |
| M18 | QA Learning Lab thin slice: 5 missions graded by deterministic checks (moved up: the first user is a fresher QA tester) | FR-08 |
| M19 | Dashboard counts and simple reports | FR-06 |

## Phase 6–8: reliability, deployment preparation, final review

| # | Milestone |
| --- | --- |
| M20 | Security and regression pass: authz matrix, rate limits, error paths, dependency audit |
| M21 | Production Docker images, environment configuration, deployment guide, hosting options |
| M22 | Final review: acceptance criteria check, MVP completion report, demo guide |

## Deferred beyond the MVP (from PRD section 6 and review)

Local agent (FR-09), Selenium, Appium, Postman and CI/CD integrations, five named agents, open-ended
conversation without a model, notifications, custom roles, SSO, billing, enterprise multi-tenancy,
mobile automation, recruitment marketplace (MVP scope doc). Each is recorded in [TECHNICAL_DEBT.md](TECHNICAL_DEBT.md)
or [ARCHITECTURE_DECISIONS.md](ARCHITECTURE_DECISIONS.md) when its decision is taken.
