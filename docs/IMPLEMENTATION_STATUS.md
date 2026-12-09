# Implementation status

Statuses: **Not started**, **In progress**, **Implemented** (code exists), **Tested**
(automated tests pass), **Verified** (tests pass in CI on `main` and behaviour was checked by
running it), **Blocked**. Code existing is never enough for "Tested".

Last updated: 2026-12-08

## Foundation

| Feature | Status | Evidence |
| --- | --- | --- |
| Monorepo, uv workspace, pnpm frontend stub | Verified | PR #1, CI green |
| Boundary contracts (import-linter) | Verified | Violation shown failing CI at the boundaries step (draft PR #3, closed) |
| CI: lint, types, tests, build, compose check | Verified | PR #1 |
| FastAPI app factory, settings | Verified | PR #2, uvicorn run + health curl |
| Async SQLAlchemy session, Alembic baseline | Verified | PR #2, CI upgrade/downgrade/check |
| Error shape, request id, JSON logs | Verified | PR #2, unit tests |
| Health endpoint with DB ping | Verified | PR #2, integration tests |
| ModelProvider contract, FakeProvider | Tested | M3 unit tests |
| Three-package layout with layers contract | Tested | M3; all three contracts checked both ways locally |
| Users, sessions, Argon2id, cookie auth | Verified | M4, CI green on main |
| CSRF header middleware | Verified | M4 |
| Login and register rate limits | Verified | M4 |
| Per-test transaction rollback | Verified | M4 conftest, CI |
| Workspaces, memberships, personal workspace on register | Verified | M5 |
| Owner/Member permissions, last-Owner guard | Verified | M5 |
| Workspace context (404 for non-members) and isolation harness with route meta-test | Verified | M5 |
| RLS setting per transaction; non-owner runtime role | Verified | M5 |
| RLS policies on `tf_projects`, `tf_suites`, `tf_test_cases` | Verified | M6 merged with green CI |
| Projects, suites, test cases API | Verified | M6 merged; exercised through the M7 UI |
| Domain errors in FORGE CORE mapped to HTTP by the app | Verified | M6 |
| Web UI: login, register, workspace switcher, projects, suites, test-case list and editor | Verified | M7 merged with green CI; M8 Playwright journey |
| API security headers (CSP, nosniff, no-frame, no-store; HSTS in production) | Verified | M8 unit tests and e2e |
| SPA CSP and headers (enforced in `vite preview`) | Verified | M8 e2e, fails on any CSP violation |
| Browser end-to-end journey in CI | Verified | M8 CI green on main |
| Native engine turn pipeline (rules, slot filling, interrupts, cancel, trace) | Verified | M9 merged |
| Entity extraction, Naive Bayes, decision policy, clarifying questions, references | Tested | M10: unit tests; eval 95% (76/80) held-out |
| TESTFORGE assistant skills (projects, counts, lists, summary) | Tested | M10 integration incl. cross-workspace check |
| Control-center UI: theme, mission control dashboard, 3D coverage chart, hero card, missions, XP | Tested | M10c: unit tests (stats, projection, fuzzy, capture), component tests, Playwright at 5 widths |
| HUD mode: holographic panels, tilt, generated QA insight charts, radial quick actions, lite mode | Verified | M10d: unit tests (tilt, 5 insight generators and ranking), component tests (radial menu, toggle persistence), Playwright radial menu at 5 widths |
| Achievements (8 badges from real work, celebrated once) | Tested | M10e: earned on the server (`/progress`); mission control shows them with "3 of 5" progress and celebrates new ones once (component test) |
| Mission control XP, level and streak from the server | Tested | M10e: component test with a mocked `/progress`; Playwright journey sees fresh XP after real work |
| Activity and Runs pages restyled (timeline, 7-day pulse chart with a table alternative, no inline styles) | Tested | M10e: Vitest, Playwright activity journey and five viewports |
| Command palette (Ctrl/⌘+K) | Tested | M10c component test: open, filter, Enter navigates |
| Quick bug capture: screenshot, annotate, copy report or PNG | Tested | M10c: unit tests for report and files, fallback flow component test, exercised in Chromium with a picked image; screen-share path checked by hand only |
| Responsive layout across screen sizes | Tested | M10b: Playwright at 320, 390, 820, 1366, 1920 px; no overflow, navigation, 44px touch targets |
| Conversations, messages, preferences with RLS; per-user privacy | Verified | M9: integration, isolation matrix (27 routes), RLS meta-test |
| Assistant page | Verified | M9: Vitest and Playwright (context across turns, memory across conversations) |
| Knowledge base: 30 articles, sync at startup, weighted full-text search, aliases, rare-word fallback | Verified | M11: unit (parsing, query prep), integration (sync, search, API), retrieval eval 97.5% top-3 (39/40), gate 90% |
| Assistant answers QA questions with citations (`ask_knowledge`) | Verified | M11: unit with a fake searcher, integration, Playwright journey |
| Knowledge page (browse, search with highlights, read article) | Verified | M11: Vitest (incl. no HTML injection), Playwright at five widths |
| Test-design techniques: BVA (2/3-point, decimal steps), partitions, pairwise (IPOG, verified coverage), decision tables, risk | Verified | M12: 18 unit tests with exact outputs; pairwise coverage checked by `uncovered_pairs` |
| Assistant test-design skills and `POST /api/v1/techniques/*` | Verified | M12: 8 engine tests, 3 API integration tests (auth, outputs, 422) |
| Test design page (boundaries, pairwise, risk) | Verified | M12: Vitest, Playwright journey, five viewports |
| Agent runtime: planner, runs, approval before writes, reject, generic approvals and audit with RLS | Verified (PR #19) | M13: planner unit tests, 5 runtime integration tests, isolation matrix (+6 routes), RLS meta-test |
| Assistant starts runs (`tf_plan_boundary_cases`, `StartRun` effect) | Tested (M26 changed the reply) | M13: integration. M26: the reply says the run started and where to follow it; an unknown project now shows as a failed run on the Runs page |
| Runs page (plan, review preview, approve or reject, audit trail) | Verified (PR #19) | M13: Vitest, Playwright journey (approve then cases exist), two pages x 5 viewports |
| Runs execute in a background worker: queued runs, lease-based claiming (`core_claim_agent_runs`), one transaction per step, failed tool's writes rolled back, reclaim after a dead worker, give up after 3 claims (ADR 0032) | Tested | M26: 12 run integration tests (queue then drain, approval from the database, dead-worker reclaim, live lease respected, give-up, half-written step rolled back); migration down and up; full backend suite 645 passed, local |
| Pause, resume, cancel (withdraws a pending approval) and retry from the failed step; a running run honours pause or cancel between steps | Tested | M26: integration (queued and running runs, 409 on invalid moves, Member gets 403), isolation matrix (+5 routes), role matrix (+4 author-or-owner routes) |
| Live run progress: Server-Sent Events from the audit log with `Last-Event-ID` resume, current activity and step counts | Tested | M26: integration (event order, final run snapshot, resume after an id, 404), local |
| Tool effects and autonomy levels: policy enforced in the worker, Supervised groups reversible writes into one approval, Autonomous runs them with a `step.auto_approved` audit event, final steps always ask; workspace cap set by Owners (ADR 0033) | Tested | M27: policy matrix unit tests (16); 6 autonomy integration tests (default and cap, 403 and 422, Owner-only cap, autonomous run, assistant within the cap, each level against a read/2 drafts/final plan, rejecting a grouped approval); migration down and up |
| Runs page autonomy picker (levels above the cap disabled with a reason), owner workspace limit, mode and step effect labels | Tested | M27: 2 new Vitest tests (choice sent, member sees no limit; owner changes the limit) |
| Runs page follows a run live (progress bar, current activity, Pause, Resume, Cancel, Retry) | Tested | M26: 4 Vitest tests (approve then live stream closes on finish, pause request, resume and cancel, retry); Playwright agent journey and runs pages x 5 viewports pass locally against the real worker |
| QA activity timeline (automatic events, filters by person and project) with RLS | Verified (PR #21) | M13b: 6 integration tests, isolation matrix (+7 routes), RLS meta-test |
| Server-side XP, levels, ranks, streaks, achievements (`GET /w/{id}/progress`) | Verified (PR #21) | M13b: unit tests for the maths and rules, integration (one-off XP paid once, run and approval XP) |
| Manual time log and 7-day summaries in the user's time zone | Verified (PR #21) | M13b: integration (validation, own-only delete, project filter, streak from a time entry) |
| Test-case import from .xlsx/.csv: safe reading (macros, zip bombs, limits), mapping guess, preview, all-or-nothing commit, new suites | Verified (PR #22) | M13c: 15 unit tests (incl. renamed macro workbook, zip bomb), 4 API integration tests, isolation matrix (+3 routes with real uploads) |
| Test-case export to Excel, CSV, PDF and Word with formula-injection protection | Verified (PR #22) | M13c: unit (round trip through import, apostrophe on formulas), integration (all four formats, status filter, headers) |
| Import and export page | Verified (PR #22) | M13c: Vitest (preview, remap, multipart with CSRF header), Playwright journey (import CSV, download .xlsx), five viewports |
| Model provider adapters (OpenAI-compatible: OpenAI, Gemini, Groq, OpenRouter, NVIDIA NIM, Ollama, custom; Anthropic) | Verified (PR #24) | M14: 11 unit tests with a fake HTTP transport (payloads, headers, error mapping, no key in errors) |
| Encrypted workspace provider keys, Owner-managed connections, network guard, usage log | Verified (PR #24) | M14: secret box and network unit tests, 5 integration tests, isolation matrix (+8 routes) |
| Model form auto-fill and live model list for every BYOK provider (ADR 0039) | Tested | 2 integration tests (all 7 providers, key never echoed, guards), 2 UI tests (dropdown, fallback) |
| Assistant asks the connected model only when FORGE has no answer, labelled | Verified (PR #24) | M14: integration (history, attribution, failure fallback), Playwright journey |
| Models page | Verified (PR #24) | M14: Vitest (connect, hint only, try, member view), Playwright journey, five viewports |
| Test runs with case snapshots, results, step outcomes, complete and reopen, RLS | Verified (PR #25) | M15: 7 integration tests, isolation matrix (+8 routes), RLS meta-test, 4 unit tests for counts |
| Test run pages (start, execute with P/F/B/S keys, progress, pass rate) | Verified (PR #25) | M15: Vitest (start, record with note and step outcome, keyboard, completed view), Playwright journey, two pages x 5 viewports |
| Defects: per-project numbers, life cycle state machine, fixed and verified builds, reopen count, duplicates, assignee must be a member, RLS | Verified (PR #26) | M16: 6 life-cycle unit tests, 8 integration tests, isolation matrix (+10 routes), RLS meta-test |
| Defect evidence: PNG screenshots and text log excerpts, safe serving | Verified (PR #26) | M16: unit (PNG by content, canvas limit, binary refused, names), integration (upload, serve with nosniff, delete, permissions) |
| Triage help: severity suggestion with reasons and likely duplicates | Verified (PR #26) | M16: unit (rules, whole words, ranking), integration (project-scoped, exclude self) |
| Defect pages and "Report defect" from a failed result | Verified (PR #26) | M16: Vitest (list filters, triage then report, transitions, evidence), Playwright journey (fail, report, attach, fix, verify), three pages x 5 viewports |
| Playwright JSON report parser, failure signatures, grouping and draft text | Verified (PR #27) | M17: 17 unit tests on a real 1.65.2 report, bad files, Hypothesis property test for normalisation |
| Playwright import as a completed test run, idempotent by file hash, draft defects with merge suggestions | Verified (PR #27) | M17: 6 integration tests, isolation matrix (+2 routes), rate limit |
| Draft defect review (approve, reject, merge; atomic; audited) | Verified (PR #27) | M17: integration (atomic failure, 409 on repeat), Vitest, Playwright journey |
| Import form and draft review page | Verified (PR #27) | M17: Vitest, Playwright journey, two pages x 5 viewports |
| Learning Lab missions (6) with structured answers and rule-based grading | Verified (PR #28) | M18: 14 unit tests incl. a model answer per mission that passes, wrong answers with targeted feedback, malformed answers refused |
| Mission attempts, best attempt, 25 XP once per user, evidence-based skill levels, RLS | Verified (PR #28) | M18: 2 integration tests (XP once, failed attempt 0 XP, progress), isolation matrix (+4 routes), RLS meta-test |
| Learning Lab and mission pages | Verified (PR #28) | M18: Vitest (list with skills, submit and feedback), Playwright journey (fail, read feedback, pass, +25 XP), two pages x 5 viewports |
| Report metrics: readiness, latest result per case, run trend, defect flow per week (user's time zone), median time to close, reopen rate, flaky tests, rule-based findings | Verified (PR #29) | M19: 6 unit tests with hand-worked numbers (time-zone week boundary, drafts and deprecated cases left out, thresholds) |
| Project report and workspace overview API, Excel/PDF/Word report export | Verified (PR #29) | M19: 2 integration tests (real import plus manual runs and a defect; exports carry the same numbers; formula guard), isolation matrix (+3 routes) |
| Sign in with Google: OIDC code flow with PKCE, state bound to the browser, nonce, RS256 ID token checks, match by `sub`, no linking by email (ADR 0030) | Tested | M24: 37 unit tests against a fake Google signing real RS256 tokens (audience, issuer, expiry, azp, nonce, wrong key, alg none, HS256 confusion, tampering, key rotation, PKCE RFC vector, open-redirect paths); 21 integration tests (sign-up, return by `sub`, login CSRF, replay, expiry, cancel, unverified email, no takeover of a password account, connect from Account, one-to-one links). Live Google not yet exercised: needs Parth's OAuth client |
| Password sign-in switch (`PASSWORD_AUTH_ENABLED`) and `/auth/methods` | Tested | M24: integration (403 when off), settings refuse an install with no sign-in method |
| Local mode: no login page for one person on their own computer, localhost and private clients only | Verified (PR #34) | M24: 5 integration tests (off by default, owner created then reused, existing owner chosen, public client, other host names and LAN address refused, CSRF header needed). Exercised on Parth's PC on the production stack: `/auth/methods` shows local, `/auth/local` signs in his existing account |
| Login page Google button, Account page, local-mode auto entry | Tested | M24: 8 Vitest tests (button and href, Google only, hidden when not set up, callback error text, connect, connected, local entry, refusal) |
| Quick start: drop zone and Browse files on Mission control and Projects, page-wide drop guard, file classified by type and size, new or existing project, hand-off to the spreadsheet import preview or the Playwright import form (ADR 0031) | Tested | M25: 9 Vitest tests (classification, limits, PDF/Word explanation, name from file, hand-off; drop to new project and preview, browse to existing project, refusal, no-project workspace and drop outside the zone); Playwright journey on the real stack drops a CSV, creates the project, previews and imports; Projects and Mission control at laptop and phone-small, all local |
| Flaky test detector: identity, retry, same-build and flip signals, noisy-OR score, verdicts, confidence, causes, next step (ADR 0029) | Tested | M23: 16 unit tests with hand-worked scores (regression vs flaky, retry with little history, browser-specific, 30-run window, quarantine needs confidence) |
| Flaky tests API, report and overview use the detector | Tested | M23: 2 integration tests (real Playwright import plus manual runs; counts, order, evidence, 404), isolation matrix (+1 route), report and overview tests updated |
| Flaky test radar page, test-case badges, project-card flaky count | Tested | M23: Vitest (4 radar tests, report link), Playwright journey (import, report finding, radar), radar page x 5 viewports, all local |
| Report page and project-card health line | Verified (PR #29) | M19: Vitest (report page, project cards), Playwright (report after an import, PDF download), report page x 5 viewports |
| Role matrix: Member gets 403 on owner-only and author-or-owner routes, never on others | Verified (PR #30) | M20: 79 integration cases (every workspace route) plus a classification check |
| SSRF guard treats every non-global address as private (100.64.0.0/10, unique-local, mapped IPv4) | Verified (PR #30) | M20: 8 new forge-core tests incl. 100.100.100.200 and metadata in IPv6 forms |
| Per-user limits on assistant messages, provider check/try, uploads and exports (429 with Retry-After) | Verified (PR #30) | M20: 2 integration tests (shared export budget, other users unaffected; assistant limit) |
| Runtime role cannot change `alembic_version` | Verified (PR #30) | M20: integration test on the role's privileges after migrations |
| Dependency audits (pip-audit, pnpm audit) | Verified (PR #30) | M20: both clean locally after pnpm overrides; CI steps added |
| Production images (API non-root with health check; web on Caddy with CSP and same-origin API) | Verified (PR #31) | M21: built locally and in CI; image runs as uid 10001; 30 knowledge articles packaged |
| `compose.prod.yml` with migration job and trusted-proxy client IPs | Verified (PR #31) | M21: started from an empty database; `scripts/smoke-prod.sh` passes locally; CI job added; two clients behind Caddy get separate login limits |
| Caddyfile headers match the SPA policy | Verified (PR #31) | M21: Vitest drift check (`frontend/deploy.test.ts`) |
| Public hosting | Not started | Needs Parth's approval (spend and public deploy); options compared in DEPLOYMENT_GUIDE |
| Activity page | Verified (PR #21) | M13b: Vitest, Playwright journey (XP, timeline, log and delete time), five viewports |
| Generated API types with CI drift check | Verified | M7 CI |
| PWA manifest, icons, service worker (app shell only) | Verified (M7 merged with green CI) | M7: build output checked; service worker registered in Chromium |

## forge-agent: live QA agent (ADR 0035)

| Feature | Status | Evidence |
| --- | --- | --- |
| Independent `forge-agent` package and CLI (`run`, `explore`, `check`), never imports the backend | Tested | QA1: import contract and AST test |
| Plain-language and JSON scenario language with line-numbered errors and suggestions; http(s) only; capped waits | Tested | QA1: 41 parser and loader tests incl. round trips of every example |
| Live browser runs (Chromium, Chrome, Edge, Firefox, WebKit through Playwright), fresh profile, downloads off | Tested (Chromium and installed Chrome; Edge, Firefox and WebKit not yet exercised) | QA1: browser tests against loopback pages; 3 demo scenarios in real Chrome |
| Explainable element finding that refuses ambiguous targets; `css=`, `testid=`, `label=`, `placeholder=`, `text=` | Tested | QA1: ambiguity test shows nothing was clicked |
| Evidence: per-step screenshots, console errors, failed requests, page errors | Tested | QA1 |
| Secrets from `${env:NAME}`, masked with password-like fields in all output | Tested | QA1: runner, report and CLI tests |
| HTML and JSON reports | Tested | QA1: escaping and no-secret tests; screenshots in the PR |
| Explore mode: page snapshot and deterministic draft cases with their rule | Tested | QA1: 5 drafting tests and a real-browser snapshot of the demo |
| Import agent runs (`report.json` or ZIP) as a completed test run with per-step outcomes; same file twice returns the first run | Verified | QA2: unit tests on real Chrome reports, 3 Postgres integration tests; imported real runs through the UI (screenshots in the PR) |
| Failed scenarios become signed draft defects with the failing screenshot and a page-evidence log; same failure not drafted twice | Verified | QA2: integration test reads the stored PNG back |
| `forge-agent pack`: ZIP of reports and named screenshots only | Verified | QA2: 3 CLI tests incl. a path outside the run folder left out |
| Android runs through Appium + UiAutomator2 (BlueStacks, emulators, USB phones) with the same scenarios; `launch app`, `swipe`, `scroll to`, `press back` | Tested | QA4: 30 driver tests on a fake app, 11 tests against a fake Appium server incl. `run --android` end to end; not yet run on a real device |
| Android element finding (text, accessibility label, resource id, hint, field label) that refuses ambiguity and acts on a position-checked handle | Tested | QA4: ambiguity, moved-element and disabled-button tests show nothing was tapped |
| `forge-agent devices` (adb devices/connect, BlueStacks HD-Adb, Appium status) and `forge-agent inspect` (elements with the scenario line for each) | Tested | QA4: CLI tests with a fake adb and fake Appium |
| Import JUnit XML (Maven Surefire/Failsafe, Gradle, pytest), TestNG `testng-results.xml` and Robot Framework `output.xml`, one file or a ZIP, as a run with draft defects | Tested | QA5a: 17 parser tests incl. a real Surefire 3.5.2 + JUnit 5 report, DTD refusal, redaction; 1 Postgres integration test through `/imports/xunit` |
| `forge-agent suite maven\|gradle\|pytest\|robot` runs the project's suite and packs fresh result files | Tested | QA5a: 8 tests incl. a real pytest run through the CLI; tried by hand with a real Maven + JUnit 5 project |
| Export scenarios as Selenium Java, pytest and Robot code | Not started | QA5b |
| Pairing, mission tool, live view, generation, workflow packs | Not started | QA3, QA6, QA7 |

## Device lab (post-MVP, ADR 0017)

| Feature | Status | Evidence |
| --- | --- | --- |
| Device lab design (in-app browser, Android emulator and USB phone, exploration capture, local agent security) | Implemented (design doc; no code) | docs/design/device-lab.md |
| Local agent (pairing, tickets, preflight) | Not started | DL1 |
| In-app browser | Not started | DL2 |
| Android phone and emulator viewer | Not started | DL3 to DL5 |
| Exploration recorder | Not started | DL6 |
| iOS | Not started (needs a Mac or a paid cloud; decision with Parth) | DL7 |

## ALIE: Adaptive Locator Intelligence Engine (ADR 0034)

| Feature | Status | Evidence |
| --- | --- | --- |
| Repository audit, architecture assessment and milestone plan | Implemented (design doc; no code) | docs/design/alie.md, AL1 |
| `alie` package with no runtime dependencies, independent of FORGE (import contracts) | Tested | AL2: dependency and import-isolation tests; both new contracts shown failing on a planted import |
| Normalized element model (`ElementSnapshot`, `ScreenContext`), JSON with schema version, privacy rules (no input values, capped text) | Tested | AL2: unit tests incl. a Hypothesis round-trip property and 12 refusal cases |
| Platform kind mapping (web, Android, iOS, Windows UI Automation) | Tested | AL2: unit tests per platform |
| Framework-neutral locators with per-platform strategies | Tested | AL2: unit tests |
| Adapter contract (`AutomationAdapter`), error hierarchy, actions | Tested | AL2: protocol check; contract suite |
| Fake adapter and reusable adapter contract suite | Tested | AL2: fake passes the suite in two configurations; the suite catches a deliberately broken adapter |
| Selenium adapter | Not started | AL3 |
| Self-healing (fingerprints, store, matching, confidence, healing, validation) | Not started | AL4 to AL9 |

## PRD acceptance criteria

| # | Criterion | Status | Milestone |
| --- | --- | --- | --- |
| 1 | Register and log in | Verified (M4 merged with green CI; register, me, logout checked with curl against uvicorn). M24 adds Google sign-in (Tested) beside passwords | M4, M24 |
| 2 | Native FORGE engine without an external API (as defined in MVP ADR-001) | Verified (M10 to M13 merged with green CI; M22 acceptance test answers knowledge, test-design, count and follow-up questions and runs an approved agent task with all outbound HTTP blocked and no model connected) | M10–M13, M22 |
| 3 | Conversational context | Verified (M9 merged; M10 adds references to the project in focus) | M9, M10 |
| 4 | Retrieve relevant QA knowledge | Verified (M11 merged with green CI; search API, assistant skill with citations, Knowledge page; retrieval gate in CI) | M11 |
| 5 | Connect an external AI provider | Verified (PR #24; M14: OpenAI-compatible and Anthropic adapters, encrypted keys, check, try, assistant fallback, usage; Playwright against a fake compatible server) | M14 |
| 6 | Agent plans and executes an approved task | Verified (PR #19; M13: boundary and pairwise test-case tasks; stops before writing; approve or reject; audited) | M13, M17 |
| 7 | Create QA projects and test cases | Verified (API and UI merged with green CI; Playwright journey in M8) | M6, M7 |
| 8 | Record and verify defects | Verified (PR #26; M16: report from a failed result, evidence, fixed and verified builds, reopen; Playwright journey) | M16 |
| 9 | Import Playwright results | Verified (PR #27; M17: real 1.65.2 report; run, results, grouped draft defects, review; Playwright journey) | M17 |
| 10 | Installable PWA | Verified in CI and Chromium (manifest with 192/512/maskable icons, service worker registers, also behind Caddy in the production stack in M22; install prompt not yet checked on a physical device) | M7, M22 |
