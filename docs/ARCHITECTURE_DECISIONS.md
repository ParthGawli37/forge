# Architecture decisions

Full records live in [`adr/`](adr/). This page is the index and the log of departures from
the PRD and System Architecture Document (SAD).

All interface work also follows the persistent [UX principles](UX_PRINCIPLES.md) (Parth, 5 Dec 2026).

| ADR | Decision | Status |
| --- | --- | --- |
| [0001](adr/0001-modular-monolith-in-a-monorepo.md) | Modular monolith in a monorepo; boundaries enforced by import-linter | Accepted |
| [0002](adr/0002-async-sqlalchemy-and-explicit-commits.md) | Async SQLAlchemy, Alembic, explicit commits | Accepted |
| [0003](adr/0003-provider-contract-in-forge-core.md) | Provider-neutral ModelProvider contract inside FORGE CORE | Accepted |
| [0006](adr/0006-testforge-data-model-and-domain-errors.md) | TESTFORGE data model, composite tenant foreign keys, domain errors in FORGE CORE | Accepted |
| [0005](adr/0005-workspace-context-and-database-roles.md) | Workspace context, Owner/Member, RLS setting per transaction, non-owner runtime role | Accepted |
| [0004](adr/0004-cookie-sessions-not-jwt.md) | Argon2id passwords, server-side sessions in an httpOnly cookie, CSRF header, rate limits | Accepted |
| [0011](adr/0011-responsive-layout-and-viewport-checks.md) | Responsive layout (phone, tablet, laptop, large) with viewport checks in CI | Accepted |
| [0013](adr/0013-control-center-ui-gamification-and-bug-capture.md) | Control-center UI, derived XP and missions, canvas 3D chart, command palette, quick bug capture | Accepted |
| [0017](adr/0017-device-lab-local-agent.md) | Device lab as the first toolset of the local agent (FR-09): loopback stream plane with backend-signed tickets, ADB and scrcpy, headless emulator, deterministic exploration capture | Proposed |
| [0014](adr/0014-hud-mode-holographic-dashboard.md) | HUD mode on mission control: holographic panels, CSS 3D tilt, generated QA insight charts, radial quick actions, lite mode | Accepted |
| [0016](adr/0016-ux-principles-and-achievements.md) | Persistent UX principles (UX_PRINCIPLES.md); achievements derived from real work, celebrated once | Accepted |
| [0012](adr/0012-knowledge-base-full-text-search.md) | Knowledge base: original Markdown articles, Postgres full-text search with aliases, cited answers | Accepted |
| [0015](adr/0015-deterministic-test-design-techniques.md) | QA test-design techniques as pure functions (BVA, partitions, pairwise, decision tables, risk) | Accepted |
| [0018](adr/0018-agent-runtime-approvals-and-audit.md) | Agent runtime: HTN-lite plans, approval before any write, audit log | Accepted |
| [0019](adr/0019-qa-activity-tracking-and-server-side-xp.md) | QA activity tracking and server-side XP, streaks and achievements | Accepted |
| [0020](adr/0020-spreadsheet-import-and-document-export.md) | Spreadsheet import with preview and mapping; export to Excel, CSV, PDF and Word | Accepted |
| [0021](adr/0021-byok-model-providers.md) | Bring-your-own-key model providers with encrypted keys and a network guard | Accepted |
| [0022](adr/0022-test-runs-with-case-snapshots.md) | Test runs hold a snapshot of each case; results, completion, pass rate | Accepted |
| [0023](adr/0023-defects-life-cycle-and-evidence.md) | Defects with a life-cycle state machine, verification builds, PNG and log evidence, triage help | Accepted |
| [0024](adr/0024-playwright-import-with-draft-defects.md) | Playwright import as a test run; draft defects reviewed by a person in one audited decision | Accepted |
| [0025](adr/0025-learning-lab-missions-graded-by-rules.md) | Learning Lab missions with structured answers graded by deterministic rules; 25 XP for a first pass | Accepted |
| [0026](adr/0026-reports-from-stored-data.md) | Project reports and workspace overview computed on request by pure functions; findings from fixed rules; Excel, PDF and Word exports | Accepted |
| [0027](adr/0027-security-baseline-for-the-mvp.md) | Security pass: role matrix test, non-global addresses count as private, per-user cost limits, schema version locked to the migration role, dependency audits in CI | Accepted |
| [0030](adr/0030-google-sign-in-and-local-mode.md) | Sign in with Google (OIDC code flow with PKCE, server-side, matched by `sub`, no linking by email), password sign-in as a switch, single-user local mode for localhost | Accepted |
| [0031](adr/0031-quick-start-from-a-file.md) | Quick start: drop or browse for a file, choose a new or existing project, hand it in memory to the existing import preview | Accepted |
| [0032](adr/0032-runs-in-a-background-worker.md) | Agent runs execute in a background worker: Postgres queue with leases and a SECURITY DEFINER claim function, one transaction per step, pause, resume, cancel, retry, live progress over Server-Sent Events | Accepted |
| [0033](adr/0033-autonomy-levels-and-tool-effects.md) | Tools declare an effect (read, write_reversible, write_final, external); runs have an autonomy level (assist, supervised, autonomous) capped per workspace by an Owner; the runtime decides which steps ask, and nothing final runs unasked | Accepted |
| [0034](adr/0034-alie-independent-locator-engine.md) | ALIE (Adaptive Locator Intelligence Engine) is a fourth, independent package that runs in the test process: framework-free core with adapters behind extras, local SQLite history, optional bounded AI advisor, never edits test source | Accepted |
| [0036](adr/0036-agent-run-import.md) | forge-agent runs reach FORGE by upload (report.json or a ZIP from `forge-agent pack`): a completed test run, one result per scenario with step outcomes, failed scenarios as signed draft defects with the failing screenshot and page evidence; pairing and the mission tool move to QA3 | Accepted |
| [0037](adr/0037-forge-agent-android.md) | forge-agent drives Android apps (BlueStacks, emulators, USB phones) through Appium + UiAutomator2 with its own standard-library W3C client; finds the one visible node in the hierarchy and acts on a position-checked handle; `noReset` always; screenshots withheld when a secret is readable | Accepted |
| [0038](adr/0038-java-python-results.md) | Java and Python tools: JUnit XML, TestNG and Robot Framework results go through the Playwright import pipeline (`/imports/xunit`, defusedxml, no DTDs, logs and properties never read); drafts give the tool's rerun command; `forge-agent suite` runs Maven, Gradle, pytest or Robot and packs only fresh result files | Accepted |
| [0039](adr/0039-live-model-list.md) | Choosing a provider fills the model form; the server lists the provider's models live from the entered key (never stored or logged), with typing as the fallback | Accepted |
| [0035](adr/0035-forge-agent-local-qa-agent.md) | forge-agent: an independent local QA agent that runs plain-language scenarios in live browsers (Playwright; installed Chrome and Edge too), later Android via Appium; explainable element finding that refuses ambiguity; evidence and JSON/HTML reports; deterministic exploration drafts | Accepted |
| [0029](adr/0029-flaky-test-detection.md) | Flaky test detection from stored run history: retry, same-build and flip signals, noisy-OR score, verdicts and next steps from fixed rules | Accepted |
| [0028](adr/0028-production-packaging-one-machine-compose.md) | Production images (non-root API, Caddy web) and one-machine compose with migrations as a job; forwarded IPs trusted only from Caddy | Accepted |
| [0010](adr/0010-native-understanding-entities-naive-bayes-policy.md) | Entities, rules, hand-written Naive Bayes, decision policy with clarification, eval gate at 90% | Accepted |
| [0009](adr/0009-native-engine-turn-pipeline-and-memory.md) | Pure engine with effects, skills and packs, frame dialogue state in Postgres, per-user memory | Accepted |
| [0008](adr/0008-security-headers-and-browser-e2e.md) | Security headers on every API response, strict SPA CSP, Playwright journey in CI | Accepted |
| [0007](adr/0007-frontend-typed-client-and-pwa-caching.md) | Generated typed API client with CI drift check, workspace-first query keys, PWA caches only the app shell | Accepted |

## MVP scope decisions

The [MVP scope and architecture decisions](https://claude.ai/artifact/RnmgmBRUcBYgx5hF7fqvVm) doc
(accepted 5 Dec 2026 under the engineering mandate) holds three ADRs that govern this repository:

| ADR | Decision |
| --- | --- |
| MVP-001 Native intelligence | FORGE CORE is a deterministic, QA-scoped engine that runs with no model: entity extraction, rule-first intent classification plus hand-written Naive Bayes with a confidence threshold, frame dialogue state in Postgres, full-text retrieval with citations, rule engine and decision policy, HTN-lite planner, runtime with approval gates, verification by tool postconditions, template responses. Models (Ollama, BYOK) are optional and call the engine as tools. A labelled intent eval runs in CI (90% to start). No claim of LLM equivalence. |
| MVP-002 Modular monolith | One FastAPI app and one Postgres. `forge_core` (knowledge, memory, conversation, runtime, providers, packs) never imports `testforge` or the app. `testforge` is the QA domain pack. The app (`forge_app` here) holds routers, auth and settings. Tables prefixed `core_` and `tf_` (`app_` for the app layer). |
| MVP-003 Tenancy | User, Workspace, Membership (Owner or Member). `workspace_id` on every owned row; routes `/w/{id}/...`; repository layer filters by workspace; Postgres RLS via `SET LOCAL app.workspace_id` with a non-owner database role; cross-workspace tests for every table. Provider keys encrypted per workspace, managed by Owners. |

Scope (updated 5 Dec 2026, see below): primary user is an individual QA tester, starting with a fresher, inside multi-user workspaces; providers are one OpenAI-compatible adapter plus Anthropic; Playwright
JSON import creates draft defects needing approval; Postgres only; Learning Lab after the 10 PRD
criteria; hosting under about $25 a month, nothing paid without approval.

## Departures from the source documents

| Source says | We do | Why | Recorded in |
| --- | --- | --- | --- |
| SAD: service-oriented | One backend with enforced modules | Cost and simplicity; extraction stays cheap | ADR 0001 |
| SAD: SQLite development fallback | Postgres everywhere | Dialect drift hides bugs | ADR 0001 |
| PRD: enterprise multi-tenancy out of scope | Simple workspace tenancy from day one, with RLS | Retrofitting tenant ids is costly | MVP-003 |
| PRD FR-02: independent conversation engine | Domain-scoped conversation; open-ended chat only with a model | Honest capability; no pretend chatbot | MVP-001 |
| Playwright import design D1: owner/editor/viewer | Owner/Member per MVP-003 | The scope ADR governs; the import design adapts in M17 | This page |
| Playwright import design: import_jobs, draft_defects tables and an agent run with per-item approval | Imports are test runs; drafts are defects in the draft state; one atomic review decision with audit events | The tables from M15 and M16 already hold the data; fewer moving parts, same approval rule | ADR 0024 |
| PRD: role-based access control | Two workspace roles (Owner, Member) | Enough for teams of 2 to 10; custom roles later | MVP-003 |
| MVP scope: primary user is a QA team of 2 to 10 | Primary user is an individual QA tester, starting with a fresher (Parth), using multi-user workspaces so teams still work | Parth's answer, 5 Dec 2026 | This page, roadmap |
| MVP scope: Learning Lab after the 10 PRD criteria | Learning Lab moves up to M18, right after the Playwright import, ahead of reports | A fresher is the first user; learning is core value | Roadmap |
| MVP-001 wording "models are optional tools" | Unchanged, and confirmed: FORGE's own engine plus a bring-your-own-key harness for any provider (Ollama, Anthropic, OpenAI, Gemini and others) | Parth's answer, 5 Dec 2026 | ADR 0009, M14 |
| SAD section 3: the local agent talks only to the backend | Control through the backend; live video and input go directly between the FORGE tab and the agent on 127.0.0.1 with backend-signed tickets | Latency and bandwidth for 30 to 60 fps streams | ADR 0017 |
| PRD: no device lab; FR-09 local agent deferred beyond the MVP | Device lab added as the local agent's first toolset, scheduled after the MVP core QA milestones; manual testing only, no mobile automation orchestration | Parth's request, 5 Dec 2026 | ADR 0017, roadmap |
| PRD: no activity tracking or gamification | QA activity timeline, manual time log, summaries, server-side XP, streaks and achievements (M13b) | Parth's request and persistent UX principle, 5 Dec 2026 | ADR 0019 |
| PRD AC 1: a user can register and log in | Unchanged on normal installs; Google sign-in added beside passwords; optional `LOCAL_MODE` (off by default, localhost only) skips the login page for one person evaluating FORGE on their own computer | Parth's request, 6 Dec 2026 | ADR 0030 |
| PRD: no flaky test detection | Flaky test radar scored from stored manual and imported runs; replaces the M19 retry-only count | Parth's request, 6 Dec 2026 | ADR 0029 |
| PRD: no file import or export | Excel/CSV test-case import with preview and mapping; Excel, CSV, PDF and Word export (M13c) | Parth's request, 5 Dec 2026 | Roadmap M13c |
| SAD layer 2: WebSockets | Server-Sent Events for live run progress; no WebSockets until two-way live control is needed | One-way updates; works through Caddy and the Vite proxy, reconnects by itself | ADR 0032 |
| ADR 0018: runs execute inside the request | Runs execute in a background worker per API process, claimed from Postgres with leases | Missions must survive reloads and be pausable (P1, approved by Parth 7 Dec 2026) | ADR 0032 |
| ADR 0018: every write waits for its own approval | Autonomy levels: Supervised approves a plan's reversible writes together; Autonomous runs them unasked and audits each; final steps always ask | The brief's autonomy levels, enforced in code (P1, approved by Parth 7 Dec 2026) | ADR 0033 |
| MVP scope: Selenium and Appium deferred; Postgres only | ALIE, a self-healing locator library for Selenium first (then Playwright, Appium, desktop) that runs in the tester's process with its own SQLite history; FORGE still does not orchestrate test runs, and the app stays Postgres-only | Parth's request, 8 Dec 2026; healing must happen where the driver lives | ADR 0034, [design](design/alie.md) |
| PRD: mobile automation orchestration out of the MVP; ADR 0017: device lab is manual testing only | forge-agent automates live browsers now and Android apps (Appium on BlueStacks or any emulator) next, for any website or app; Java and Python tool support (QA5) | Parth's request, 8 Dec 2026, after the MVP was complete | ADR 0035 |
| ADR-003: people are the only principals | AI actors and agents are principals with their own hashed tokens, a responsible person, a Member's rights at most, and an audited trail | Forge as shared memory for humans, LLMs and agents (Parth, 18 Dec 2026) | ADR 0040 |
| (none: new capability) | One capability registry with allow/ask/deny per actor, served as REST and as an MCP server at /api/mcp | Forge as a connector Claude and agents work in (Parth, 18 Dec 2026) | ADR 0041 |
| (none: new capability) | Project documents with every version kept, passages that cite their place, full-text search with citations, and read capabilities for AI clients | Forge as shared project memory (Parth, 18 Dec 2026, MVP step 3) | ADR 0042 |
