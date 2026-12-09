# Daily progress

## 2026-12-09

- QA5a (ADR 0038): FORGE now takes results from Java and Python tools. Test runs > Import results
  > Java and Python test results reads JUnit XML (Maven, Gradle, pytest), TestNG
  `testng-results.xml` and Robot Framework `output.xml`, alone or zipped, through the same
  pipeline as Playwright: a completed run, flaky tests from Surefire reruns, and one draft defect
  per distinct failure with the command that runs that test again. `forge-agent suite maven`
  (or `gradle`, `pytest`, `robot`) runs the project's own suite and packs only the result files
  it wrote. Tried with a real Maven + JUnit 5 project. Export to code is QA5b.
- QA4 live on BlueStacks (Parth's PC): connect, Appium session, launch, reading the screen and
  scroll to worked on the real device. Two fixes from it: UiAutomator2 returns a missing label as
  the string "null", which made every tap on a row without a label refuse as "kept changing"
  (the fake app now answers the same way, so the tests catch it); and an app hidden from the
  launcher (BlueStacks Settings) now gets a hint to name its activity.
- QA4 merged (PR 45). Appium 3.9.1 and UiAutomator2 were already on Parth's PC and pass
  `appium driver doctor`; forge-agent there is on the merged version. The live BlueStacks run
  waits for BlueStacks to be open with ADB on.
- Models page (ADR 0039): choosing a provider fills the name and address; entering the key
  loads that provider's models into a dropdown through a new server endpoint (the key stays on
  the server side). Works for Anthropic, OpenAI, Gemini, Groq, OpenRouter, NVIDIA NIM and Ollama;
  typing a model id remains the fallback. Saved connections can switch model after a check.

## 2026-12-08

- QA4 (ADR 0037): the agent drives Android apps. `forge-agent run x.forge --android` talks to
  an Appium server (UiAutomator2) on the tester's PC, so BlueStacks, Android Studio emulators
  and USB phones all work. Same scenarios, plus `launch app`, `swipe`, `scroll to` and
  `press back`. Elements are found in the screen hierarchy and refused when ambiguous, and the
  tap goes to a handle whose position was checked. `forge-agent devices` finds the device
  (including BlueStacks' own adb) and checks Appium; `forge-agent inspect` lists what is on
  the screen with the line that names each element. QA2 merged (PR 44).
- QA1 follow-up: a last CodeRabbit round on PR 43 arrived as it merged. Fixed in PR 44: secrets
  scrubbed from every step field before progress prints, run reports show addresses without
  query or fragment, actions hit the exact element that passed the ambiguity check, placeholder
  echoes masked, page text that looks like `${env:}` or `css=` never reaches a draft, file-input
  forms not drafted, samples respect minlength, ARIA button names and option labels read.
- QA2 (ADR 0036): agent runs come into FORGE. `forge-agent pack` zips run folders; Test runs >
  Import results > FORGE agent runs turns them into a completed run (one result per scenario
  with step outcomes), and each failed scenario into a draft defect with the failing screenshot
  and page errors attached. Tried with 3 real Chrome runs of the society-billing demo. Pairing
  and the mission tool moved to QA3 with the live view, since they need a machine credential.
- Parth asked for FORGE to act as his QA agent in a live browser and on Android apps (Appium on
  BlueStacks or any emulator), for any website or app (TickBoxes is the first), with Java and
  Python tool support. Phase 12 planned (QA1 to QA7, ADR 0035). QA1: the `forge-agent`
  package runs plain-language scenarios in a real browser (Chrome, Edge, Chromium, Firefox,
  WebKit), finds elements explainably and refuses ambiguous ones, records a screenshot per step
  plus console and network problems, writes HTML and JSON reports, and drafts test cases by
  exploring a page. A society-billing demo (login, owner bills, reconcile, unreconcile with a
  reason, audit trail) stands in for TickBoxes until Parth shares its workflow.
- Parth assigned ALIE, an Adaptive Locator Intelligence Engine (self-healing locators, Selenium
  first). AL1: audited the repository (no existing locator or healing code; Selenium and Appium
  were deferred from the MVP; device lab DL6 planned its own locator derivation) and wrote the
  architecture and plan in docs/design/alie.md. Decision (ADR 0034): ALIE is a fourth,
  independent package that runs in the test process, with a framework-free core, adapters behind
  optional extras, local SQLite history, an optional bounded AI advisor and no edits to test
  source. Milestones AL2 to AL15 added to the roadmap.
- Found and fixed an order-dependent M27 test (approvals in one test transaction share a
  timestamp; the test read the "last" one). It failed AL1's CI once.
- AL2: the `alie` package. Normalized element model for web, Android, iOS and desktop, locators
  with per-platform strategies, the adapter contract and error types, an in-memory fake adapter
  and a contract suite every future adapter must pass. Two new import contracts keep ALIE
  independent of FORGE and its core free of automation frameworks.

## 2026-12-07

- M27: autonomy levels. Every tool now declares an effect (read, reversible write, final
  write, external) and every run an autonomy level (Assist, Supervised, Autonomous). The worker
  applies the policy in code: Supervised asks once for all planned drafts, Autonomous saves
  drafts by itself and audits each, and nothing final ever runs without a person. Owners set
  the workspace limit; the Runs page has the picker. Fixed a bug from M26 where a run approved
  three times was given up as if it had crashed the worker. ADR 0033.

- Parth approved the audit's plan order. P1 started with M26: agent runs now execute in a
  background worker instead of inside a web request. Postgres is the queue (leases, `SKIP
  LOCKED`, a small claim function), each step is its own transaction, a dead worker's run is
  picked up again, and a failing step leaves none of its writes. Runs can be paused, resumed,
  cancelled and retried, and the Runs page follows them live over Server-Sent Events. ADR 0032.

- Product and architecture audit against Parth's new product direction brief (workspace-first,
  missions, Claude Assisted mode, Documentation Studio, model routing, Academy). Audit only, no
  code: [docs/design/product-audit-2026-12.md](design/product-audit-2026-12.md). Verified in
  code: missions can grow from `core_agent_runs`, but runs execute inside the request with no
  pause, cancel or live progress; providers are text-only with no capability routing; no
  requirements or traceability; three separate "start work" entry points. Claude in Chrome
  can't be driven by FORGE; the viable path is a FORGE MCP server that Claude calls, and
  BlueStacks is reachable natively through ADB. Proposed phases P1 to P7 wait for Parth's
  approval. The NexusQA screenshots the brief mentions are not in the project files.

- M25: quick start from a file (Parth's request). Mission control and Projects now open with a
  Quick start panel: drag a file onto it (or anywhere on the page) or press "Browse files" for
  the system file picker, which has its own search. Excel or CSV test cases and Playwright
  JSON reports are recognised at once; PDF and Word get a clear "not imported yet" note. Pick a
  new project (named from the file) or an existing one, and FORGE opens the matching import
  preview with the file already loaded. Nothing is saved until you confirm there. Frontend
  only, reuses the M13c and M17 imports. ADR 0031.

- Launched FORGE in local mode on Parth's computer (Docker Desktop, demo data). Found a real
  bug: Release readiness said "Progress is unavailable" because Chrome on Windows in India
  sends the legacy zone name `Asia/Calcutta`, which the Debian 13 images (API and Postgres) no
  longer ship. Fixed: `forge_core.activity.zone` resolves legacy names to their current name
  (`Asia/Kolkata`) from the `tzdata` Python package, now a forge-core dependency. The prod
  smoke test checks a legacy name against the real images.

## 2026-12-06

- M24: sign in with Google and a local mode (Parth's request). "Continue with Google" is the
  first button on the login page: OpenID Connect with PKCE, the code exchanged server-side,
  the ID token verified (signature, issuer, audience, expiry, nonce), the flow bound to the
  browser by a state cookie. Accounts match on Google's account id, and an existing password
  account is never taken over by email: its owner connects Google from the new Account page.
  Email and password stay as a fallback and can be switched off. `LOCAL_MODE=true` skips the
  login page for one person on their own computer (localhost only), as Parth asked while he
  tries the product. Two tables, one migration. ADR 0030. Creating the Google OAuth client is
  Parth's step (DEPLOYMENT_GUIDE).

- M23: flaky test detection (Parth's request). Each test's last 30 passed or failed runs,
  manual and imported, give three signals: passed on a retry, both outcomes on one build, and
  result flips beyond the first. A noisy-OR score, fixed thresholds and a small decision policy
  give a verdict (flaky, suspect, failing, stable), confidence, likely causes and a next step.
  A regression is reported as failing, not flaky. New Flaky test radar page per project,
  badges on test cases, a count on project cards; the report now uses the same detector. No
  migration. ADR 0029.

## 2026-12-05

- M22: final review. All 10 PRD acceptance criteria are Verified. Criterion 2 is now proved by
  a test that blocks every outbound HTTP call. The demo path was walked through in a browser
  against the production stack, which led to an empty-state fix on the report page.
  `docs/MVP_COMPLETION_REPORT.md` and `docs/DEMO_GUIDE.md` are written. M21 merged (PR #31).
- M21: production packaging.
  - There are two images. The API runs as non-root and is health-checked. The web image is
    Caddy with HTTPS, the CSP, and the API on the same origin.
  - `compose.prod.yml` runs migrations as a separate job before the API starts.
  - A smoke test runs in CI.
  - Client IPs are trusted only from the proxy, which pays the M4 debt.
  - The deployment guide covers backups and restore, plus a hosting comparison. The
    recommendation is a VPS at about $12 to $24 a month.

  Nothing is hosted. ADR 0028. M20 merged (PR #30).
- M20: security pass.
  - A role matrix test now checks every route with a Member's session.
  - Fixed an SSRF gap: provider URLs in 100.64.0.0/10, such as Alibaba Cloud's metadata
    address, were treated as public.
  - Added per-user limits on model calls, uploads and exports.
  - Only the migration role can now change the schema version.
  - CI audits Python and npm dependencies. Four moderate build-time advisories are fixed with
    overrides.

  ADR 0027. M19 merged (PR #29).
- M19: reports. Each project has a Report page. It shows findings (critical defects open, pass
  rate swings, ready cases never run, flaky tests, reopen rate, incomplete cases), headline
  numbers, the pass rate of the last 10 runs, the latest result per case, and defects opened and
  closed per week. Each finding states the data it is based on. Download as Excel, PDF or Word.
  Project cards now show active and critical defects and the last pass rate. ADR 0026. M18
  merged (PR #28).
- M18: Learning Lab. Six short missions (boundaries, partitions, bug report, severity and
  priority, decision table, reading a Playwright failure) with structured answers. Rules grade
  each answer and the feedback says exactly what to fix. Pass at 70% for 25 XP once. Skill
  levels come from best scores. Found and fixed an accessibility bug: the result panel's name
  was the score heading, not "Result". ADR 0025. M17 merged (PR #27); PRD criterion 9 Verified.
- M17: Playwright import. Upload a JSON report on the Test runs page: it becomes a completed
  run (results per browser, flaky marked, attachment paths kept), and each distinct failure
  becomes one draft defect, with a merge suggestion when an open defect has the same
  signature. Review approves, rejects or merges drafts in one audited decision. Tested against
  a real Playwright 1.65.2 report. PRD criterion 9 is Tested. ADR 0024. M16 merged (PR #26).
- M16: defects. Report from a failed test result (steps and note carried over), PNG and log
  evidence, life cycle with fixed-in and verified-in builds, reopen count, duplicates, assignee
  checked by a database key to memberships. Deterministic triage suggests a severity with
  reasons and lists similar open defects. PRD criterion 8 is now Tested. ADR 0023. M15 merged
  (PR #25).
- M15: test runs. A run copies each ready case when it starts, so later edits never change what
  was executed. Record passed, failed, blocked or skipped with a note and per-step outcomes;
  complete or reopen; pass rate excludes skipped. Run pages with P/F/B/S and J/K keys. ADR 0022.
  M14 merged (PR #24).
- M14: bring-your-own-key models. Anthropic and OpenAI-compatible adapters (OpenAI, Gemini, Groq,
  OpenRouter, NVIDIA NIM, Ollama, custom), keys encrypted with AES-GCM, Owner-managed
  connections, check and try, the assistant asks the model only when FORGE has no answer and
  labels the reply, usage log, Models page. ADR 0021. M13b and M13c merged (PRs #21, #22).
- M10e: mission control now shows XP, level, streak and achievements from `GET /progress`, so
  numbers match the Activity page and count real work only (the browser-side estimate and the
  visit streak are gone). Activity restyled: progress panel with badge progress, 7-day pulse
  chart, colour-coded timeline. Runs inline styles moved to CSS. Activity and Runs in Ctrl+K.
- M10d merged (PR #20) with green CI: HUD mode is Verified.
- M13c: import test cases from Excel or CSV (preview, column mapping, confirm; macro and
  zip-bomb checks) and export them as Excel, CSV, PDF or Word. ADR 0020.
- M13b: QA activity tracking (Parth's request). Every project, test case, ready case, agent run
  and approval lands on a timeline with server-side XP; one-off rewards are idempotent. Manual
  time log, 7-day summaries in the user's time zone, streaks, achievements and an Activity page.
  `GET /w/{id}/progress` is ready for the dashboard. ADR 0019.
- M13 merged (PR #19) with green CI: agent runtime is Verified.
- Device lab design gains an experience section (section 4.4) following Parth's persistent UX
  principle: launcher, guided setup, missions and XP from real outcomes, live screen map,
  context-aware hints, learner and pro modes, accessibility.
- Device lab design (DL0): Parth asked for an in-app browser and Android/iPhone devices inside
  FORGE without Android Studio. Checked current tool facts (WHPX only after AEHD ends 31 Dec 2026,
  scrcpy 5.0, Chrome Local Network Access, Appetize pricing). Wrote docs/design/device-lab.md and
  ADR 0017: the device lab is the PRD's local agent (FR-09) with a loopback stream plane;
  roadmap Phase 9 (DL1 to DL7) after the MVP core QA milestones. Parth confirmed he wants both
  automatic tool setup and element capture while exploring.
- Wrote the walking skeleton implementation plan.
- M1 merged (PR #1): repository layout, tooling, CI.
- M2 merged (PR #2): FastAPI, async database, Alembic, errors, request ids, health.
- M3 (PR #3): FORGE CORE provider contract and test double, stricter boundary contracts, project
  documents and learning notes, CLAUDE.md project instructions.
- Received the autonomous engineering mandate; roadmap extended through FORGE CORE and TESTFORGE.
- Adopted the accepted MVP scope ADRs: three top-level packages (`forge_core`, `testforge`,
  `forge_app`) with a layers contract; Owner/Member roles; RLS in M5; roadmap Phase 4 rebuilt
  around the native pipeline. The Playwright import design's runtime tables (agent runs, steps,
  approval requests, audit events) land in M13 as `core_` tables.
- M4 (auth) built on a stacked branch while PR #4 runs CI: Argon2id, cookie sessions, CSRF
  header, rate limits, per-test rollback; 43 tests pass locally.
- M4 merged (PR #5). M5 (workspaces, Owner/Member, workspace context, RLS plumbing with a
  non-owner `forge_app` role, isolation harness) built: 61 tests pass.
- M5 merged (PR #6). M6 built: TESTFORGE projects, suites, test cases with composite foreign keys
  and RLS policies; isolation matrix covers 20 routes two ways; 98 tests pass.
- M6 merged (PR #7). M7 built: React PWA with login, workspace switcher, projects, suites,
  test-case editor; typed client generated from OpenAPI with a CI drift check; app-shell-only
  service worker; 10 frontend tests; full flow driven in Chromium against the real backend.
- M7 merged (PR #8). M8 built: API security headers, strict SPA CSP, Playwright journey in CI
  against the real stack, `docs/ARCHITECTURE.md`. Parth asked to complete the rest of the MVP;
  continuing with M9 onward, prioritising the remaining PRD criteria.
- M8 merged (PR #9) with the e2e job green. M9 built: native engine turn pipeline, frame
  dialogue state, memory, assistant API and page. Recorded Parth's answers: own engine plus
  any-provider BYOK; first user is a fresher QA tester; Learning Lab moved up to M18.
- M9 merged (PR #10). M10 built: entities, hand-written Naive Bayes with a concept lexicon,
  decision policy with clarifying questions, references to the project in focus, first
  TESTFORGE skills, eval gate (95% held-out). New requirement from Parth: every screen size;
  planned as M10b.
- Sent Parth screenshots of the UI at phone and desktop sizes. M10b built: responsive layout
  with a phone menu, card tables, 44px touch targets, and Playwright checks at five widths.
  Fixed a nondeterministic order in the assistant's case list found by CI.
- M10b merged (PR #13). M11 built: 30 original QA articles, knowledge tables with weighted
  full-text search, alias lookup and a rare-word fallback, the `ask_knowledge` skill with
  citations, a search API and a Knowledge page. The retrieval eval found four content gaps
  (SQL injection, capacity, prioritising under time pressure, "without the code"); fixed in
  the articles. A UI redesign runs in a separate thread; new pages stay structural.
- M11 merged (PR #14). M12 built: pure test-design techniques (BVA with decimal steps,
  partitions, IPOG pairwise with a coverage check, decision tables, risk), five assistant
  skills, a stateless techniques API and a Test design page. Defect triage moved to M16.
- M12 merged (PR #16). M13 built: agent runtime (HTN-lite planner, runs, approval before any
  write, rejection, generic approvals and audit for the device lab too), two TESTFORGE tasks,
  runs started from chat, and a Runs page. ADR numbers coordinated across threads (0018).
- Boundary proof: draft PR #3 with a forbidden import failed CI at the boundaries step; closed.
- M10c (UI redesign, Parth's request): dark control-center theme, mission control dashboard with
  a rotatable 3D coverage chart, hero card, missions and XP, case-strength meter, confetti on
  ready, Ctrl+K command palette, and quick bug capture with annotation. Screenshots sent to
  Parth for feedback.
- M10d (Parth asked for an interactive 3D holographic UI): HUD mode on mission control with
  holographic panels, mouse tilt, generated QA insight charts (risk matrix, suite coverage, readiness, design quality, priority
  mix) that lead with the most urgent finding, radial quick actions and a lite
  mode for phones, low-power devices and reduced motion. Screenshots sent to Parth.
- Parth set a persistent UX principle: recorded in docs/UX_PRINCIPLES.md (linked from CLAUDE.md,
  roadmap and ADR index, ADR 0016). Added achievements (8 badges from real work) to mission control.
