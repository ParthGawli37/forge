# Master roadmap

The PRD and the System Architecture Document are the source of truth. This roadmap orders
the work; [IMPLEMENTATION_STATUS.md](IMPLEMENTATION_STATUS.md) records where each feature stands.

Each milestone is one pull request that leaves `main` green.

**UX principle (persistent):** every UI milestone follows [UX_PRINCIPLES.md](UX_PRINCIPLES.md): easy, engaging, futuristic and gamified, never at the cost of usability, accessibility, accuracy or credibility.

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
| M10d | HUD mode: holographic mission control, generated QA insights, achievements and radial quick actions (Parth, 5 Dec 2026) | Verified (PR #20) |
| M12 | Test-design techniques (BVA, partitions, pairwise, decision tables, risk) as pure functions, assistant skills, API and a Test design page | Verified (PR #16) |
| M10c | Control-center UI: mission control, 3D chart, missions and XP, command palette, quick bug capture (Parth, 5 Dec 2026) | Verified (PR #15) |
| M13 | Agent runtime: HTN-lite planner, runs, approval before writes, audit log, chat-started runs, Runs page | Verified (PR #19) |
| M13b | QA activity tracking: automatic timeline, manual time log, daily summaries, server-side XP, streaks and achievements, Activity page (Parth, 5 Dec 2026; ADR 0019) | Verified (PR #21) |
| M10e | Mission control and Activity use server-computed XP, streaks and achievements; Activity and Runs restyled | Verified (PR #23) |
| M13c | Import and export: Excel/CSV test-case import with preview and column mapping; export to Excel, CSV, PDF and Word (Parth, 5 Dec 2026; ADR 0020) | Verified (PR #22) |
| M14 | Bring-your-own-key models: OpenAI-compatible and Anthropic adapters, encrypted keys, Owner-managed connections, check and try, assistant falls back to the model, usage log, Models page (ADR 0021) | Verified (PR #24) |
| M15 | Test runs: start from ready cases with a snapshot, record pass, fail, blocked or skipped with notes and step outcomes, complete or reopen, pass rate, run pages with keyboard shortcuts (ADR 0022) | Verified (PR #25) |
| M16 | Defects: life cycle with verification builds and reopen count, PNG and log evidence, report from a failed result, severity and duplicate suggestions, defect pages (ADR 0023) | Verified (PR #26) |
| M17 | Playwright import: real-report parser, failure signatures and grouping, completed run with results, draft defects with merge suggestions, atomic review with audit (ADR 0024) | Verified (PR #27) |
| M18 | Learning Lab: six practical missions with structured answers, rule-based grading and feedback, attempts, evidence-based skill levels, 25 XP per first pass (ADR 0025) | Verified (PR #28) |
| M19 | Reports: project report (case readiness, latest results, run trend, defect flow, flaky tests, rule-based findings), Excel/PDF/Word export, workspace overview on project cards (ADR 0026) | Verified (PR #29) |
| M20 | Security pass: role matrix test over every route, SSRF fix for shared address space, per-user limits on model calls, uploads and exports, schema version locked to the migration role, dependency audits in CI (ADR 0027) | Verified (PR #30) |
| M21 | Production images (API, Caddy web), one-machine `compose.prod.yml`, smoke test in CI, trusted-proxy client IPs, deployment guide with hosting comparison; nothing hosted (ADR 0028) | Verified (PR #31) |
| M22 | Final review: acceptance criteria check (criterion 2 proved with outbound HTTP blocked), MVP completion report, demo guide walked through on the production stack | Verified (PR #32) |
| M23 | Flaky test detection: scores each test's history from manual and imported runs (retry, same-build and flip signals), verdicts, likely causes and next steps; Flaky test radar page, test-case badges, project-card count, report uses the same detector (Parth, 6 Dec 2026; ADR 0029) | Tested |
| M24 | Sign in with Google (OIDC, PKCE, server-side; connect from Account; no linking by email), password switch, single-user local mode for localhost (Parth, 6 Dec 2026; ADR 0030) | Tested |
| M25 | Quick start from a file: drag and drop or browse (system file picker) on Mission control and Projects, new or existing project, hands the file to the existing spreadsheet or Playwright import preview (Parth, 7 Dec 2026; ADR 0031) | Tested |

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

## Phase 9: device lab (after the MVP core QA milestones)

Parth's request (5 Dec 2026): test websites and Android apps inside FORGE without Android Studio.
Design: [docs/design/device-lab.md](design/device-lab.md), ADR 0017. Needs M13 (runtime,
approvals) and M16 (defects). It is the first toolset of the PRD's local agent (FR-09).

| # | Milestone | Status |
| --- | --- | --- |
| DL0 | Design, ADR 0017, roadmap entry | In progress |
| DL1 | Agent skeleton, pairing, tickets, Host/Origin checks, preflight, Device lab page | Not started |
| DL2 | In-app browser: screencast, input, device presets and frames, quick capture | Not started |
| DL3 | Real Android phone over USB: viewer, taps, APK install, screenshot to draft defect | Not started |
| DL4 | Emulator setup (consented, checksummed downloads) and headless lifecycle | Not started |
| DL5 | Smooth video and control with the scrcpy server and WebCodecs | Not started |
| DL6 | Exploration recorder: elements, locators, findings rules, draft test cases and defects | Not started |
| DL7 | iOS: Mac agent or paid cloud adapter, decided with Parth | Not started |

## Deferred beyond the MVP (from PRD section 6 and review)

Local agent features beyond the device lab (FR-09 terminal operations and local test execution), Selenium, Appium, Postman and CI/CD integrations, five named agents, open-ended
conversation without a model, notifications, custom roles, SSO, billing, enterprise multi-tenancy,
mobile automation, recruitment marketplace (MVP scope doc). Each is recorded in [TECHNICAL_DEBT.md](TECHNICAL_DEBT.md)
or [ARCHITECTURE_DECISIONS.md](ARCHITECTURE_DECISIONS.md) when its decision is taken.

## Phase 10: product direction (approved 7 Dec 2026, P1 first)

The 7 Dec 2026 audit ([docs/design/product-audit-2026-12.md](design/product-audit-2026-12.md))
proposes phases P1 Mission engine, P2 Workspace shell, P3 Execution contract and Claude
Assisted (MCP), P4 Requirements and Documentation Studio, P5 Model routing, P6 Native devices
(device lab DL1 to DL3), P7 Academy modes. Parth approved the plan order on 7 Dec 2026; the
workspace-first home, gamification change and MCP approach are still proposals, decided by ADR
when their phase starts.

| # | Milestone | Status |
| --- | --- | --- |
| M26 | P1: runs execute in a background worker (Postgres queue, leases), pause, resume, cancel, retry, live progress over SSE (ADR 0032) | Tested |
| M27 | P1: tool effect levels and autonomy policy (assist, supervised, autonomous) enforced in the runtime, capped per workspace (ADR 0033); time and cost limits deferred to when slow or paid tools exist | Tested |

## Phase 11: ALIE, the Adaptive Locator Intelligence Engine (Parth, 8 Dec 2026)

Self-healing locators for Selenium first, then Playwright, Appium and desktop, as an
independent package (`backend/packages/alie`) that runs in the tester's process with no AI key.
Audit, architecture and acceptance criteria: [docs/design/alie.md](design/alie.md), ADR 0034.
AL9 completes the mission's Definition of Done ("ALIE 0.1").

| # | Milestone | Status |
| --- | --- | --- |
| AL1 | Repository audit, architecture assessment and plan; ADR 0034 | Implemented (PR #41, docs) |
| AL2 | Core: normalized element model, locators, adapter contract, fake adapter, contract suite | Tested |
| AL3 | Selenium adapter (`alie[selenium]`) on a dedicated test application | Not started |
| AL4 | Element fingerprints, volatility detection, stable alternative locators, configurable weights | Not started |
| AL5 | Locator store and history (SQLite behind a `HistoryStore` protocol) | Not started |
| AL6 | Deterministic matching (Levels 1 and 2) with scenario fixtures | Not started |
| AL7 | Confidence: match score, bands, ambiguity margin, explanations | Not started |
| AL8 | Self-healing execution and JSON reports, suggest-only (never acts on a replacement until AL9) | Not started |
| AL9 | Pre-action validation and action policy, post-state check after; healing may act only while the CI false-positive gate (zero wrong-element actions on all 15 scenario kinds) passes; overrides and rollback, CLI, human-readable reports (ALIE 0.1) | Not started |
| AL10 | Learning from execution history | Not started |
| AL11 | Optional AI reasoner (OpenAI-compatible, redaction, timeouts, budgets) | Not started |
| AL12 | Playwright adapter | Not started |
| AL13 | Appium adapter | Not started |
| AL14 | Desktop adapter | Not started |
| AL15 | Larger benchmark (keeps the AL9 false-positive gate), threshold review, security review, Python version matrix, user guide | Not started |
| AL-I | Healing reports in TESTFORGE (import, review, flakiness signal) | Not started |

## Phase 12: forge-agent, the live QA agent (Parth, 8 Dec 2026)

FORGE as Parth's QA agent on his own PC, for any website or Android app: plain-language
scenarios run in a live browser (and later on Android through Appium), with evidence, reports,
exploration and generated cases. Independent package `backend/packages/forge-agent`, ADR 0035.

| # | Milestone | Status |
| --- | --- | --- |
| QA1 | Browser agent: scenario language (plain text and JSON), live Chromium, Chrome, Edge, Firefox, WebKit; explainable element finding that refuses ambiguity; evidence; HTML and JSON reports; explore mode drafting cases; CLI | Tested (PR #43 merged, CI green; run on Chrome here, not yet on Parth's PC) |
| QA2 | Results into FORGE (ADR 0036): upload `report.json` or a ZIP from `forge-agent pack`; a completed test run with step outcomes; failures as draft defects with the failing screenshot and page evidence | Verified (PR 44 merged; real Chrome runs imported through the UI) |
| QA3 | Live view and run page in FORGE: pairing with backend-signed tickets (ADR 0017) and a mission tool with effect `external` (moved from QA2, ADR 0036), scenario editor, run button, step timeline, screenshots, learner and pro modes | Not started |
| QA4 | Android (ADR 0037): Appium (UiAutomator2) driver with its own W3C client for BlueStacks, Android Studio or other emulators and USB phones, same scenarios plus launch, swipe, scroll to and back; `devices` and `inspect` commands. Android explore moves to QA6 | Implemented (merged, PR 45; Appium ready on Parth's PC 9 Dec, live BlueStacks run waits for BlueStacks with ADB on) |
| QA5a | Java and Python tools (ADR 0038): import JUnit XML (Maven, Gradle, pytest), TestNG and Robot Framework results as runs and draft defects; `forge-agent suite` runs Maven, Gradle, pytest and Robot suites and packs their results | Tested (real Maven + JUnit 5 and pytest runs) |
| QA5b | Export scenarios as Selenium Java (TestNG), pytest (Playwright or Selenium) and Robot Framework | Not started |
| QA6 | Generate scenarios from requirements and user stories (native rules; optional BYOK models with the free-provider fallback) | Not started |
| QA7 | Optional workflow packs: TickBoxes first, from Parth's material | Not started |
