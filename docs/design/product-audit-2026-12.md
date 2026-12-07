# FORGE product and architecture audit

- Date: 7 December 2026
- Requested by: Parth, from the "FORGE: Product Direction & Evolution Brief" (section 15)
- Scope: audit only. Nothing in this document is implemented yet. Decisions marked
  **Proposed** wait for Parth's approval before they become ADRs.
- Baseline: `main` at `83ecea8` (M1 to M25, PR 37).
- Method: every claim below was checked in the code, not only in the docs. File paths are
  relative to the repository root. Where a behaviour was not exercised by running it, the
  inventory says **Needs verification**.

## 0. Summary

### Top findings

1. **The foundations the brief asks for mostly exist, but under other names and in pieces.**
   Missions are `core_agent_runs`; approvals and audit are generic (`core_approval_requests`,
   `core_audit_events`); the execution contract is 80% of `tf_test_results`; the document
   engine is `testforge/reports/export.py` and `testforge/transfer/export.py`; file ingestion
   is `features/quickstart/`. The work is mostly **connecting and promoting** these, not
   rebuilding them.
2. **The agent runtime is the biggest architectural gap.** It runs inside the HTTP request
   (`forge_core/runtime/service.py`), has 4 tools and 2 task methods
   (`testforge/agent/tools.py`), no pause, resume or cancel endpoint, no retries and no live
   progress channel. Missions as the brief describes them need a durable background runner
   first. A Postgres-backed job table is enough; no Redis or broker is needed.
3. **The model-provider layer is text-only.** `forge_core/providers/contract.py` has
   `Message(role, content: str)`, no images, no tool calls, no streaming. `ModelInfo.capabilities`
   exists but nothing fills or reads it. There is one default connection per workspace and no
   fallback chain or cost tracking (tokens only). Capability-aware routing is a real gap.
4. **Claude in Chrome and BlueStacks cannot be driven by FORGE.** Claude in Chrome only
   accepts commands from Claude's own clients (Claude Code, the Claude apps) over a native
   messaging bridge that needs a claude.ai sign-in. The viable design inverts control:
   **FORGE exposes an MCP server, and Claude (with Chrome or computer use) calls FORGE** to
   fetch the mission brief and submit structured results. BlueStacks exposes ADB, so the
   native path is the already-designed device lab (ADR 0017) talking ADB to BlueStacks.
5. **The UI is module-first.** Nine sidebar destinations
   (`frontend/src/features/workspaces/Layout.tsx`), a stats dashboard as home, and every
   project feature behind a row of six buttons on the project page. There is no single place
   to say what you want done. The assistant, Quick start and the Runs page are three separate
   entry points to what should be one composer.
6. **Vocabulary collides.** "Missions" already means dashboard goals (`dashboard/stats.ts`
   `missionsFor`) and Learning Lab exercises (`testforge/learning/missions.py`); "Runs" (agent
   runs) sits beside "Test runs". The brief adds a third meaning of "mission". This must be
   settled before any UI work.
7. **Requirements and traceability do not exist.** There is no requirements entity, no link
   from test cases to requirements, and no PDF or Word import (ADR 0031 says so). The brief's
   first example journey ("analyse requirements") cannot start today.
8. **The brief conflicts with standing decisions in four places** (section 0.3). None is
   blocking; each has a proposed resolution.

### Recommended phased plan (Proposed, for Parth's approval)

| Phase | Outcome | Reuses | Size |
| --- | --- | --- | --- |
| **P1 Mission engine** | Durable missions: background runner, pause, resume, cancel, retry, live progress over SSE, autonomy policy enforced in the runtime | `core_agent_runs/steps`, approvals, audit, planner | 2 milestones |
| **P2 Workspace shell** | Workspace-first home: one composer (text, drop, browse), context panel, mission view; old pages become secondary surfaces | QuickStart classifier, assistant conversation API, runs API, palette | 2 milestones |
| **P3 Execution contract and Claude Assisted** | One result contract with provenance and review status; result evidence; FORGE MCP server so Claude Code or Claude desktop (with Chrome) can run a mission and report back | `tf_test_results`, `tf_defect_attachments`, draft-review pattern from M17 | 2 milestones |
| **P4 Requirements and Documentation Studio** | Requirements from text, Markdown, DOCX and PDF; traceability; versioned documents (test plan, RTM, daily report, summary, release readiness) with preview, edit, regenerate, ZIP package | report metrics, export writers, activity data | 3 milestones |
| **P5 Model routing** | Capability discovery and overrides, vision and tool-call support, routing per task kind, fallback chain, budgets, health | provider adapters, usage log, network guard | 1 to 2 milestones |
| **P6 Native device execution** | Local agent with Playwright browser runs and Android over ADB (real phone, emulator or BlueStacks) feeding the same contract | device lab design DL1 to DL3 | 3 milestones |
| **P7 Academy modes** | "Do it for me / with me / teach me" on missions; explanations attached to generated artefacts; skill-based progress | Learning Lab grading, knowledge base, XP rules | 1 to 2 milestones |

P1 comes first because every later phase (the workspace, Claude Assisted, documentation
regeneration) needs missions that survive a page reload and can be paused. P2 can start in
parallel once the mission API shape is fixed.

### Decisions for Parth

1. Approve the plan order (P1 then P2, others after).
2. Workspace-first home replaces Mission control as the landing page; the dashboard stays as
   "Overview" (contradiction C1).
3. Gamification is kept but re-based on demonstrated skills (contradiction C2).
4. Claude Assisted uses a FORGE MCP server plus a copy-paste handoff fallback; no attempt to
   drive Claude in Chrome directly (section C.6).
5. The NexusQA screenshots the brief mentions are **not in the project files**
   (`/mnt/project-files/uploads/` is empty). If you want them used, please upload them again.

### 0.3 Contradictions with the PRD, SAD, ADRs and UX principles

| # | Brief says | Standing source says | Proposed resolution |
| --- | --- | --- | --- |
| C1 | "Workspace-first, not dashboard-first" | PRD FR-10 lists "Dashboard"; SAD layer 1 lists "Dashboard"; ADR 0013/0014 made Mission control the home | Keep a dashboard (FR-10 is met), but make the **workspace composer the landing page** and move the dashboard to "Overview". Record as an ADR that supersedes the landing-page part of ADR 0013. No PRD change needed. |
| C2 | "Avoid meaningless gamification"; progress should reflect demonstrated skills | Project instructions and `docs/UX_PRINCIPLES.md`: gamification (missions, XP, levels, achievements, streaks) is a persistent principle | Not a real conflict: UX_PRINCIPLES already says XP must come from real data and never reward volume. Proposal: keep XP and streaks, but (a) make Academy skill levels (already evidence-based, ADR 0025) the headline, (b) drop dashboard "missions" in favour of real missions, (c) turn HUD tilt and typing effects off by default. Parth decides whether XP stays visible on the home page. |
| C3 | Specialised capabilities as "coordinated internal agents" under one identity | SAD layer 4 names five agents; MVP scope ADR cut the five named agents | Agree with both: one FORGE identity, specialised **tool packs** (QA, execution, documentation) inside one runtime. No separate agent personalities or agent processes. |
| C4 | Missions must not be tied to one synchronous HTTP request | ADR 0018 and TECHNICAL_DEBT: "runs execute inside the HTTP request" (accepted for MVP) | Pay this debt in P1 with a Postgres job table and an in-process worker (separate process optional). SAD says WebSockets; propose **Server-Sent Events** for one-way progress, which is simpler and works through Caddy unchanged. Record as an ADR departure. |
| C5 | NVIDIA NIM "a primary provider option" | ADR 0021: all providers equal behind one adapter | No change needed: NIM already works through the OpenAI-compatible adapter (`providers/catalog.py`). "Primary" becomes a default suggestion in the Models page, not a code path. |
| C6 | Selenium, Appium execution in FORGE Native | MVP scope deferred Selenium/Appium; PRD section 6 puts "complete mobile automation orchestration" out of the initial MVP | Keep deferred as orchestrators. Accept their **reports** (JUnit XML covers Selenium, Appium and most runners) through the execution contract in P3. Native Android runs come via ADB in P6. |

---

## A. Existing capability inventory

Legend: **Complete** (works, tested, fits the brief as is), **Partial** (exists but misses
something the brief needs), **Missing**, **UX** (needs UX improvement), **Arch** (needs
architectural improvement), **Verify** (needs verification by running it). A row can carry
more than one tag.

### A.1 Platform and security

| Capability | Evidence | Status |
| --- | --- | --- |
| Password auth, Argon2id, cookie sessions, CSRF header, rate limits | `backend/src/forge_app/platform/auth/`, `platform/csrf.py`, `platform/ratelimit.py` | Complete |
| Google sign-in (OIDC + PKCE) | `platform/auth/google.py`, ADR 0030 | Complete in tests; **Verify** against real Google (needs Parth's OAuth client) |
| Local mode (no login on own PC) | `platform/auth/router.py` `POST /auth/local` | Complete (exercised on Parth's PC) |
| Workspaces, Owner/Member roles, membership by existing email | `platform/workspaces/` | Partial: no invitations (no email provider), no per-project permissions |
| Tenancy: route context, repository filters, RLS, non-owner DB role | `platform/workspaces/context.py`, `forge_core/db.py`, migrations | Complete |
| Role matrix test over every workspace route | M20 integration tests | Complete |
| Per-user cost limits (in-process) | `forge_app/limits.py` | Partial, **Arch**: in-process only |
| Production images, one-machine compose, Caddy | `compose.prod.yml`, `backend/Dockerfile` | Complete; public hosting not started (needs approval) |
| PWA manifest and service worker | `frontend/vite.config.ts` | Complete; **Verify** install on a physical phone |

### A.2 FORGE CORE intelligence

| Capability | Evidence | Status |
| --- | --- | --- |
| Turn pipeline: rules, slot filling, interrupts, trace | `forge_core/engine/pipeline.py` | Complete |
| Intent classification (rules + hand-written Naive Bayes, 95% held-out) | `engine/nlu/naive_bayes.py`, `engine/nlu/entities.py` | Complete for 17 intents; **Partial** for the brief: no "objective" intent that turns a free sentence into a mission |
| Conversation memory, preferences, references to the project in focus | `forge_core/conversation/` | Complete |
| Knowledge base: 30 articles, weighted Postgres full-text search, citations | `forge_core/knowledge/`, `testforge/knowledge/articles/` | Complete; Partial on size (30 of ~60 planned), lexical only |
| Deterministic test design: BVA, partitions, pairwise (IPOG), decision tables, risk | `testforge/techniques/`, `POST /api/v1/techniques/*` | Complete |
| Assistant skills (17 intents: greet, help, remember, recall, forget, ask_knowledge, 5 test-design, plan boundary cases, list/count cases, list projects, project summary) | `forge_core/engine/core_skills.py`, `testforge/assistant/pack.py`, `testforge/assistant/design.py` | Partial: can read and design, can start only boundary-case runs; cannot import, execute, report or document |
| Model fallback when native has no answer, labelled | `forge_app/providers.py` | Complete |

### A.3 Agent runtime (missions)

| Capability | Evidence | Status |
| --- | --- | --- |
| HTN-lite planner, plans as data, step references `$n.key` | `forge_core/runtime/planner.py` | Complete |
| Tool protocol with `writes` flag; host-injected services, no raw DB in tools | `forge_core/runtime/tools.py` | Complete, **Arch**: one boolean is too coarse for autonomy levels |
| Tools and methods registered | `testforge/agent/tools.py`: 4 tools (find project, boundary cases, pairwise cases, create draft cases), 2 methods | **Partial**: too few to run a real mission |
| Runs, steps, approval before any write, reject, audit trail | `forge_core/runtime/service.py`, `forge_app/runtime.py` (`/runs`, `/approve`, `/reject`) | Complete for the MVP |
| Generic approvals and audit (`subject_type`) | `core_approval_requests`, `core_audit_events` | Complete; ready for other subjects |
| Background execution, retries, idempotency | none: `start_run` executes inline and commits | **Missing**, **Arch** |
| Pause, resume, cancel | run status allows `cancelled`, but no endpoint | **Missing** |
| Live progress (WebSocket or SSE) | none in `backend/` | **Missing** |
| Re-planning after a failed step | none (TECHNICAL_DEBT M13) | Missing |
| Runs page (plan, preview, approve, audit) | `frontend/src/features/runs/RunsPage.tsx` | Complete, **UX**: separate from where work starts |

### A.4 Model providers

| Capability | Evidence | Status |
| --- | --- | --- |
| Adapters: OpenAI-compatible (OpenAI, Gemini, Groq, OpenRouter, NVIDIA NIM, Ollama, custom) and Anthropic | `forge_core/providers/openai_compat.py`, `anthropic.py`, `catalog.py` | Complete for text |
| Encrypted workspace keys, Owner-managed, SSRF guard, check, try, usage log | `providers/service.py`, `secrets.py`, `network.py`, `core_model_usage` | Complete |
| Model listing | `list_models()` | Partial: `ModelInfo.capabilities` and `context_window` never filled |
| Vision input, tool calling, JSON mode, streaming | `contract.py` `Message.content: str` | **Missing** |
| Capability-aware routing, per-task model choice, fallback chain | one `default_connection` per workspace | **Missing** |
| Cost tracking and budgets | tokens only (TECHNICAL_DEBT M14) | Missing |
| Provider health reporting | `check_connection` on demand | Partial |
| Personal (per-user) keys | keys are per workspace | Missing (by design for MVP) |

### A.5 TESTFORGE (the brief's 18 capabilities)

| # | Brief capability | Evidence | Status |
| --- | --- | --- | --- |
| 1 | Project management | `testforge/service.py`, `api/testforge.py` | Complete; **UX** (project page is a list plus six buttons) |
| 2 | Test case management (suites, steps, priority, status) | `tf_test_cases`, `features/test-cases/TestCaseEditor.tsx` | Complete; Partial: no versions, no tags, no bulk edit, first 50 only in the list |
| 3 | Test scenario generation | techniques + `create_draft_cases` tool | Partial: from parameters only, not from requirements or documents |
| 4 | Test execution (manual) | `testforge/execution.py`, `features/test-runs/TestRunPages.tsx` (P/F/B/S keys) | Complete |
| 5 | Defect management (life cycle, verification, duplicates, triage) | `testforge/defect_service.py`, `defects/lifecycle.py`, `defects/triage.py` | Complete |
| 6 | Screenshot and evidence management | `tf_defect_attachments` (PNG, text logs, in Postgres) | Partial: evidence only on defects, not on results; Playwright attachments keep path only (`playwright/report.py` `_attachments`); Capture (`features/capture/`) copies or downloads only and is **not connected to defects** (duplicate path) |
| 7 | Daily QA logs | `core_activity_events`, `core_time_entries`, `features/activity/` | Partial: data exists; no daily report document |
| 8 | Test summary reports | `testforge/report_service.py`, `reports/export.py` (xlsx, pdf, docx) | Partial: one report shape, no templates, no versions |
| 9 | Regression tracking | run trend in `reports/metrics.py` | Partial: no regression suite or baseline comparison between builds |
| 10 | Test coverage analysis | suite coverage insights (`dashboard/insights.ts`, client side) | Partial: coverage of suites, not of requirements |
| 11 | Requirements traceability | none | **Missing** |
| 12 | Test data management | none | Missing |
| 13 | API testing support | none (knowledge articles only) | Missing |
| 14 | Web testing support | Playwright JSON import (`testforge/playwright/`) | Partial: import, not execution |
| 15 | Mobile testing support | device lab design only (`docs/design/device-lab.md`) | Missing (designed) |
| 16 | Automation framework management | none | Missing |
| 17 | Execution history | `tf_test_runs`, `tf_test_results` with `source` | Complete for manual and Playwright |
| 18 | Flaky test analysis | `testforge/flakiness/detection.py`, `features/flaky/FlakyPage.tsx` | Complete |

### A.6 File ingestion and documentation

| Capability | Evidence | Status |
| --- | --- | --- |
| Quick start drop zone and Browse files, client-side classification | `features/quickstart/QuickStart.tsx`, ADR 0031 | Complete for .xlsx, .csv, Playwright .json |
| Spreadsheet import with safe reading, mapping guess, preview, all-or-nothing commit | `testforge/transfer/`, `api/transfer.py` | Complete |
| Playwright import, idempotent by hash, grouped draft defects with review | `testforge/playwright_service.py`, `playwright/drafts.py` | Complete |
| PDF, Word, Markdown, image ingestion | none | **Missing** |
| JUnit XML (Selenium, Appium, Cypress, pytest) | none | Missing |
| Test-case export xlsx, csv, pdf, docx with formula guard | `testforge/transfer/export.py` | Complete |
| Project report export xlsx, pdf, docx | `testforge/reports/export.py` | Complete for one report |
| HTML export, ZIP package, templates, versioning, prepared/reviewed by, page numbers, charts in documents | none | **Missing** |
| PDF fonts | reportlab built-ins, Latin-1 only (TECHNICAL_DEBT M13c) | **Arch** |

### A.7 Learning and engagement

| Capability | Evidence | Status |
| --- | --- | --- |
| Learning Lab: 6 missions, rule-based grading, evidence-based skill levels | `testforge/learning/`, `features/learning/` | Complete; Partial for the brief: exercises are separate from real work |
| XP, levels, ranks, streaks, 8 achievements, server-side | `testforge/progress.py`, `forge_core/activity/progress.py`, `GET /progress` | Complete; see contradiction C2 |
| HUD mode, 3D bars, radial menu, insight generators | `features/hud/`, `features/dashboard/` | Complete; **UX**: heavy for daily use (see B) |
| Command palette, quick capture | `features/palette/`, `features/capture/` | Complete |
| Voice input | none | Missing |

### A.8 Duplicate or overlapping functionality

| Overlap | Where | Proposal |
| --- | --- | --- |
| Three "start work" entry points | Assistant (`features/assistant/`), Quick start (`features/quickstart/`), Runs (`features/runs/`) | Merge into one composer (P2); keep the pages as secondary views |
| Two screenshot paths | Capture (copies a report) and defect evidence upload | Capture creates a draft defect with the PNG attached (small, can ship in P2) |
| Two "missions" | dashboard goals (`dashboard/stats.ts`) and Learning Lab missions | Rename dashboard goals to "Goals"; Learning Lab becomes "Academy exercises"; "Mission" reserved for delegated work |
| Two "runs" | agent runs (`/runs`) and test runs (`/projects/:id/test-runs`) | Agent runs become missions; "Run" means a test run only |
| Two report surfaces | project report page and workspace overview card on the dashboard | Fold into Documentation Studio (P4) with the dashboard showing a summary |
| Client-side insight maths vs server report metrics | `dashboard/insights.ts` vs `reports/metrics.py` | Move insights to the server so documents and screens agree (P4) |

### A.9 Technical debt that blocks the vision

From `docs/TECHNICAL_DEBT.md`, the items that matter now:

- Runs execute inside the HTTP request; plans fixed at creation; no cancel (blocks missions).
- Defect evidence stored in Postgres (fine now; blocks evidence-heavy execution at scale).
- Only PNG and text evidence (blocks video, HAR, traces from Claude or Playwright).
- Imported results aren't linked to manual test cases (blocks unified coverage).
- Dashboard fetches each project's first page of cases (blocks a context-aware home at scale).
- PDF export Latin-1 only (blocks professional documents with names in other scripts).
- In-process rate and cost limiters (fine for one process; a worker process needs shared ones).

---

## B. Product experience audit

Based on the code and the screenshots in `/mnt/project-files/launch-demo/` (6 Dec, same UI as
`main` except Quick start). I did not run a new usability session; findings marked (code) come
from reading components.

### B.1 As a first-time QA learner

1. **Landing shows numbers before purpose.** Mission control opens with a greeting, four KPI
   tiles, XP, a 3D chart and an achievements toast (screenshot 1). A new user sees "0 test
   cases" and a level badge, not "what can I do here". Quick start helps but sits beside the
   charts, not in front of them.
2. **Nine top-level destinations.** Mission control, Projects, Assistant, Knowledge, Learning
   Lab, Test design, Runs, Activity, Models. Several are tools rather than places (Test design,
   Runs), and "Runs" is not the test runs a tester expects.
3. **The assistant does not say what it can do with my work.** It answers knowledge and
   technique questions well (screenshot 4) but cannot import a file, run tests or write a
   report, and there is no file drop or suggested actions in the chat (code:
   `AssistantPage.tsx` has one text input).
4. **Gamification arrives before value.** Five achievements unlocked on first real use and a
   level badge in the header compete with the work. Brief celebrations are fine; they should
   follow outcomes, not lead the page.
5. **Learning is a separate place.** The Learning Lab exercises are good, but nothing in a
   real defect, run or generated case links to "why" or "teach me".

### B.2 As an experienced QA engineer or SDET

1. **Project page is a hub of buttons.** Test runs, Defects, Report, Flaky tests (n), Import or
   export, New test case, all equal weight (screenshot 2). There is no project summary of
   what changed, what failed last, or what needs attention.
2. **No bulk operations** on test cases or defects, and the list stops at 50 (TECHNICAL_DEBT).
3. **Automation evidence is thin.** Playwright attachments keep only the file path; traces,
   videos and screenshots don't reach FORGE. JUnit XML (Selenium, Appium, Cypress) is not
   accepted.
4. **No requirements or traceability**, which experienced testers and auditors ask for first.
5. **Agent delegation is narrow and hidden.** Only boundary and pairwise case creation; the
   plan preview is good, but it lives on a separate Runs page.

### B.3 The brief's checklist

| Issue | Findings |
| --- | --- |
| Unnecessary navigation | Nine sidebar items; project features one level deeper behind buttons; Test design, Runs and Models are tools not places |
| Excessive forms | Test-case editor and defect form are plain and fine; the Learning Lab answer forms are long by design. The real excess is the **create project, then open it, then find the right button** sequence that Quick start only partly removed |
| Fragmented workflows | Failed result to defect works well (M16). Capture to defect, import to report, chat to execution, and learning to real work are all disconnected |
| Poor information hierarchy | Home ranks XP and decorative 3D charts above "what needs me now" (pending approvals, draft defects to review, failing tests) |
| Missing contextual actions | No "next step" on a project; a completed run doesn't offer "generate summary report"; a defect doesn't offer "explain" or "find similar in history" |
| Weak onboarding | No first-run path that asks what you want to do; empty states point to forms |
| Inconsistent visual patterns | HUD panels with corner brackets and typing effects on the home page vs plain tables elsewhere (screenshots 1 and 2); two radial and palette paths for the same actions |
| Friction in file ingestion | Three file kinds only; PDF and Word refused (ADR 0031); no drop into the assistant; no multi-file drop |
| Friction in agent delegation | Must phrase a boundary request precisely; pairwise only via the Runs page; nothing else can be delegated |
| Poor visibility into mission execution | No live progress, no current activity, no pause or cancel, nothing after reload except the final state |

### B.4 What already works well and must be kept

- Plain, keyboard-fast test execution (P/F/B/S) and the failed-result-to-defect flow.
- Draft defects that a person approves (M17): the right pattern for any AI or external output.
- The approval preview with resolved arguments (M13): exactly what "supervised" needs.
- Deterministic techniques with explanations; knowledge citations.
- Accessibility guard rails (five viewports, reduced motion, chart table alternatives).

---

## C. Architecture gap analysis

Each gap names what to reuse first. Package rule stays: `forge_app` → `testforge` →
`forge_core`; nothing in `forge_core` learns about QA, Claude or MCP.

### C.1 Missions (brief sections 10 and 11)

**Today:** `AgentRun` has `task`, `params`, `status`, steps and approvals; `_advance` runs
steps inline.

**Gap and proposal:**

1. **Promote `core_agent_runs` to missions** with a migration that adds: `objective` (the
   user's sentence), `project_id` (nullable, host-defined subject), `autonomy`
   (`assist|supervised|autonomous`), `current_activity`, `progress` (done/total),
   `paused_at`, `attempt`, `parent_id` (sub-missions later). Status gains `queued` and
   `paused`. No second table family.
2. **Durable runner:** a `core_jobs` table claimed with `SELECT ... FOR UPDATE SKIP LOCKED`,
   a worker loop started in the API process (and optionally as its own process with the same
   image), leases with expiry so a crashed worker's job is picked up again, idempotency key
   per step (`run_id`, `ordinal`, `attempt`). Steps that write must be idempotent or
   compensable; tools declare which.
3. **Control endpoints:** `POST /missions/{id}/pause|resume|cancel|retry`. Pause takes
   effect between steps (tools are not interrupted mid-write).
4. **Progress channel:** `GET /missions/{id}/events` as Server-Sent Events from the audit
   table (the audit log already records every transition), with polling as the fallback.
5. **Planner growth:** keep HTN-lite. Add methods per objective kind (analyse requirements,
   execute suite, import and triage, generate document package). The native engine gains an
   `objective` intent that maps a sentence to a method and asks for missing slots; a model,
   when connected, may propose a plan, but the plan is always validated by the planner
   against registered tools before anything runs.

### C.2 Autonomy and permissions (section 11)

**Today:** `Tool.writes: bool`; every write needs approval; decider is the starter or an
Owner.

**Proposal:** replace the boolean with `effect: read | write_reversible | write_final |
external` and a policy function in `forge_core/runtime` that decides per step:

| Effect | Assist | Supervised | Autonomous |
| --- | --- | --- | --- |
| read | run | run | run |
| write_reversible (drafts, new cases in draft) | ask | ask once per plan | run |
| write_final (close defect, delete) | not offered | ask | ask |
| external (call a model, reach a site, local agent) | ask | ask | run if allowed in project settings and within budget |

Project settings store the level and allowed external tools. The policy is enforced in
`_advance`, never by prompt. Execution limits (max steps, max model tokens, max wall time)
live on the mission.

### C.3 Unified execution contract (section 7)

**Today:** `tf_test_results` already has run, case, title, steps snapshot, status, step
results, note, executed by and at, external id, location, browser, duration, retries, flaky,
failure signature and attachment metadata; `tf_test_runs` has environment, build label,
source (`manual`, `playwright`) and tool version.

**Gap:** provenance beyond `source`, review status, observations, actual vs expected per
step, platform, and evidence bytes on results.

**Proposal:**

- Add to results: `provider` (`forge_manual`, `forge_playwright_import`, `forge_local_agent`,
  `claude_mcp`, `junit_import`), `review_status` (`accepted`, `pending_review`, `rejected`),
  `observations` (text), `platform`; per-step `actual` alongside the existing outcome.
- Generalise `tf_defect_attachments` into `tf_evidence` with a subject (`defect`, `result`,
  `mission`) and broaden types (JPEG, WebM, HAR, Playwright trace zip) with size caps.
  Keep bytes in Postgres for now; add an object-storage adapter when hosting is approved.
- A versioned JSON schema (`execution-result/v1`) published from the API so any provider
  (Claude via MCP, the local agent, a CI job) submits the same shape.
- **Rule:** results from any provider other than a person in FORGE land as
  `pending_review` and do not count in pass rates until accepted, the same way M17 draft
  defects work. This keeps "verified execution data is the source of truth" true.

### C.4 Model routing (section 6)

**Proposal, in `forge_core/providers`:**

- `Message.content` becomes text or a list of parts (text, image). Adapters map parts per
  protocol; non-vision models refuse images before the call.
- `ModelCapabilities(vision, tools, json, streaming, context_window)`: from the provider's
  model list where it says so, from a small checked-in table for known models, from a probe
  ("Try" already exists), and from Owner overrides. Unknown means "not assumed".
- Routing policy: task kinds (`chat`, `summarise`, `extract`, `plan`, `vision`) map to an
  ordered list of connections; the first one whose capabilities fit is used, the rest are
  the fallback chain on `ProviderUnavailableError` or rate limits. Native FORGE is always the
  last fallback where a native skill exists.
- Budgets: per workspace and per mission token caps; cost from an Owner-edited price table
  (prices change too often to hard-code; TECHNICAL_DEBT M14 already notes this).
- Health: last check result, latency and error rate per connection from `core_model_usage`.
- Token efficiency is already the design (deterministic first, model only as fallback).
  Keep it: imports, metrics, status updates, duplicates and document formatting stay native.

### C.5 Requirements and traceability (section 8.11, journey 1)

- New `tf_requirements` (key, title, text, source document, section, priority) and
  `tf_requirement_links` (requirement to test case), workspace-owned with RLS.
- Ingestion: Markdown and plain text natively; DOCX with `python-docx` (already a dependency
  for export); PDF text with a pure-Python reader (`pypdf`), with the same safety limits as
  spreadsheet import (size, page count, no scripts). Deterministic extraction (numbered
  items, "shall/must/should" sentences, headings) produces drafts a person accepts; a model,
  if connected, can propose more, clearly labelled.
- Coverage = requirements with at least one ready case and their latest result; RTM export
  from the same query.

### C.6 Claude Assisted mode and external execution (section 7)

**What is and isn't possible (checked 7 Dec 2026):**

| Mechanism | Viable? | Why |
| --- | --- | --- |
| FORGE sends commands to Claude in Chrome | **No** | The extension is driven only by Claude's own clients (Claude Code, Claude apps) through a native messaging host and Anthropic's bridge, and needs a claude.ai sign-in; Claude Code keeps Chrome off with API-key auth ([docs](https://code.claude.com/docs/en/chrome)). There is no public API for a third-party app. |
| FORGE runs Claude Code headless on the server with Chrome | **No** | Same sign-in rule, and it would run against Parth's personal plan from a server, which is not appropriate for a multi-user product. |
| **Claude calls FORGE through an MCP server** | **Yes** | Claude Code (with `--chrome`), Claude desktop and Cowork all accept MCP servers. FORGE exposes tools; the person starts the work in Claude; Claude drives Chrome and reports structured results to FORGE. |
| Structured handoff (copy a mission brief, paste results JSON back) | **Yes** | Works with any agent or a person; the fallback when MCP isn't set up. |
| FORGE drives BlueStacks directly | **Yes, through ADB** | BlueStacks 5 has an "Android Debug Bridge" toggle under Settings, Advanced ([BlueStacks help](https://support.bluestacks.com/hc/en-us/articles/23925869130381-How-to-enable-Android-Debug-Bridge-on-BlueStacks-5)), so the device lab's ADB path (ADR 0017, DL3) treats it like any Android device. Needs the local agent; not from a hosted server. |
| Claude drives BlueStacks | **Yes, but in Claude** | BlueStacks publishes an agent skill for Claude Cowork that uses ADB ([BlueStacks blog](https://www.bluestacks.com/blog/bluestacks-exclusives/bluestacks-claude-codex-setup-en.html)); Claude computer use also works. Results come back to FORGE through the same MCP tools. |
| Playwright native runs | **Yes** | Local agent runs Playwright (DL2) or the user's own suite, then the existing import. |

**Proposed design:**

- A `forge_app/mcp/` adapter (official MCP Python SDK, Streamable HTTP at `/mcp`) that
  exposes a small tool set: `list_missions`, `get_mission_brief` (objective, environment,
  cases with steps and expected results, known defects), `submit_result` (the
  `execution-result/v1` shape), `attach_evidence`, `report_observation`,
  `propose_defect` (lands as a draft defect).
- Auth: personal access tokens created in FORGE, scoped to one workspace and optionally one
  project, hashed at rest, expiring, revocable, shown once. Rate limited like uploads.
- Every write lands as `pending_review` or a draft; nothing an external agent sends changes a
  pass rate or closes a defect without a person.
- Provenance: `provider = claude_mcp`, plus the client name the MCP session reports.
- Works without hosting: on Parth's PC, Claude Code connects to `http://localhost/mcp`.
  A hosted FORGE would need public hosting approval first.
- Mission view shows "Waiting for Claude" with the copyable brief and the MCP setup
  instructions, so the handoff is explicit rather than pretend automation.

### C.7 Documentation Studio (section 9)

- `tf_documents` (type, title, template, status draft/final, prepared_by, reviewed_by) and
  `tf_document_versions` (number, generated_at, **data snapshot** as JSON, editable narrative
  sections, generator version). Computed tables and charts are rebuilt from the snapshot,
  never typed by a model; model text goes only in narrative sections and is labelled.
- One renderer per format behind a `DocumentWriter` interface, reusing today's reportlab,
  openpyxl and python-docx code; add HTML (also used for the in-app preview) and ZIP.
  Embed a Unicode font (Noto Sans) for PDF.
- Charts in documents: server-side SVG to PNG from the same metrics the screens use.
- Types in order of value and available data: test summary, test execution report, defect
  register, daily QA report (activity data exists), release readiness (metrics exist), test
  case workbook (export exists), test plan (template plus project data), RTM (needs C.5),
  regression report (needs build comparison), root-cause analysis (needs defect fields for
  cause; later).
- This is product code in `testforge` (QA documents) with the generic versioned-document
  mechanism in `forge_core`, so a future ULTRON can reuse it.

### C.8 Workspace-first frontend (section 4)

- New home route `/w/:id` = Workspace: composer plus context panel plus mission list.
  Mission control moves to `/w/:id/overview`.
- **Composer** reuses: QuickStart's classifier (`quickstart/classify`), the conversation API
  (messages), and the mission API. Text goes to the native engine; if the engine returns a
  plan, the composer shows it as a mission card to approve.
- **Context panel** renders per mission kind (requirements, execution, documents, learning);
  each panel is built from existing components (case table, run executor, report page).
- **Mission view** subscribes to SSE; shows current activity, progress, evidence, approvals,
  audit; pause, resume, cancel.
- Voice: the Web Speech API is Chromium-centric and Chrome sends audio to Google for
  recognition, which conflicts with local-first privacy. **Defer**; revisit with a local
  model (for example Whisper via Ollama-style local servers) if Parth wants it.

### C.9 What not to build (cutting complexity)

- No microservices, message broker, Redis or Kubernetes: one API image plus optional worker
  process from the same image, Postgres for jobs and events.
- No multiple agent personalities or agent-to-agent chat.
- No self-healing locators, Cypress runner, or CI/CD template generator yet (NexusQA-style
  feature count). Accept JUnit XML instead, which covers most runners in one parser.
- No attempt to automate Claude in Chrome or BlueStacks from FORGE.
- No WebSockets until two-way live control is needed (device lab streams already go direct
  to the local agent).

---

## D. Target experience specification

### D.1 Principles applied

One composer, one FORGE voice, progressive disclosure, real data only, review before
anything counts, plain tables one click from any visual, everything keyboard reachable,
works at 320 px.

### D.2 Navigation (from nine items to five)

| New | Replaces |
| --- | --- |
| **Workspace** (home: composer, active missions, needs-you queue) | Mission control (moves to Overview), Runs, Assistant entry |
| **Projects** (cases, runs, defects, requirements, documents per project) | Projects, Test design (becomes a composer action and a case-editor helper) |
| **Library** (knowledge, documents across projects) | Knowledge |
| **Academy** (exercises, skills, guided modes) | Learning Lab, Activity (progress moves here) |
| **Settings** (models, workspace, members, MCP tokens, autonomy) | Models, Account |

Command palette and keyboard shortcuts stay; the radial menu stays in HUD mode only.

### D.3 Workspace home (desktop)

```
+--------+-------------------------------------------------------------+--------------------+
| FORGE  |  Project: Checkout v  Env: staging v  Mode: Supervised v     |  NEEDS YOU (3)     |
|        |                                                             |  - Approve plan:   |
| Work-  |   What should FORGE do?                                     |    "Regression on  |
| space  |  +-------------------------------------------------------+  |    Checkout"       |
| Proj-  |  | Test the coupon flow on web and Android, then write    |  |  - 4 draft defects |
| ects   |  | the summary report                                      |  |    to review       |
| Lib-   |  |                                     [Attach] [Send >]  |  |  - 2 Claude results|
| rary   |  +-------------------------------------------------------+  |    pending review  |
| Acad-  |   Drop files here: requirements, spreadsheets, reports     |                    |
| emy    |                                                             |  RECENT            |
|        |   Suggested for Checkout:                                   |  - Run #12: 3 fail |
| Set-   |   [Re-run the 3 failed cases] [Review flaky tests (6)]     |  - Summary v3 ready|
| tings  |   [Generate release readiness]                              |                    |
|        |                                                             |                    |
|        |   ACTIVE MISSIONS                                           |                    |
|        |   > Coupon flow regression   Running  4/9  "Executing TC-7" |                    |
|        |   > Requirements v2 analysis Waiting for your approval      |                    |
+--------+-------------------------------------------------------------+--------------------+
```

Phone: the right column becomes a "Needs you" chip above the composer; missions are a list
below; the sidebar becomes a bottom bar with five items.

Suggestions are generated from real state (failed results, flaky verdicts, drafts waiting,
stale runs), each naming the data behind it, like today's insight generators.

### D.4 Mission view

```
+--------------------------------------------------------------------------------------+
| Coupon flow regression                    Supervised   [Pause] [Cancel]  ...         |
| Objective: Test the coupon flow on web and Android, then write the summary report    |
| Progress  ######----  6 of 9 steps   Now: executing "Expired coupon is rejected"     |
+------------------------------+-------------------------------------------------------+
| PLAN                         |  CONTEXT PANEL (changes with the step)                 |
| v Find project Checkout      |                                                       |
| v Pick 9 cases (coupon tag)  |   Execution: Run #13, staging, build 2.4.1            |
| v Web: 7 via Playwright      |   Case        Web     Android   Evidence             |
| > Android: 2 via Claude      |   TC-4 apply  pass    pass      2 screenshots        |
|   (waiting for Claude)       |   TC-7 expire fail    -         log, screenshot      |
| o Validate results           |   ...                                                 |
| o Draft defects (approval)   |   [Open run]  [Show as table]                          |
| o Summary report (approval)  |                                                       |
|                              |   Waiting for Claude: [Copy brief] [How to connect]    |
| APPROVALS  AUDIT  EVIDENCE   |                                                       |
+------------------------------+-------------------------------------------------------+
```

### D.5 Adaptive context panels

| Mission kind | Panel shows | Actions |
| --- | --- | --- |
| Requirements analysis | Document outline; extracted requirements (draft/accepted); generated scenarios; coverage gaps | Accept, edit, link to cases, generate cases (technique picker) |
| Execution | Run grid by case and platform; current case; evidence strip; provider badge per result | Pause, resume, re-run failed, accept or reject external results, report defect |
| Documentation | Live HTML preview; data source list with "as of" time; narrative sections | Edit narrative, regenerate from latest data, download one format, download package |
| Learning | Explanation of the step; the technique article; a short exercise built from this project's data | "Do it for me", "Do it with me" (step-by-step, user acts), "Teach me how" |

### D.6 Key journeys

1. **First-time user with a requirements document.** Opens FORGE, sees the composer and
   "Drop a requirements document, a spreadsheet of test cases or a Playwright report". Drops
   a DOCX. FORGE proposes "Analyse requirements for a new project 'Visitor management'"
   (supervised). Approves. The panel fills with 14 extracted requirements; the user accepts
   12, edits 2. FORGE suggests "Generate test scenarios (boundary and decision table where
   inputs have limits)". Draft cases appear linked to requirements; coverage shows 2 gaps.
   A "Why this case?" link on each case opens the technique explanation. (Needs P1, P2, P4.)
2. **SDET imports automation results.** Drops `results.json` (or JUnit XML) on the
   workspace. The mission imports, groups failures, drafts defects, compares with the last
   build and marks new failures vs known flaky. The user reviews drafts in the panel and
   generates the execution report. (Mostly exists today; needs P2 for the flow, P3 for JUnit.)
3. **Claude Assisted web check.** Types "Check the visitor sign-in flow on staging with
   Claude". FORGE builds the brief from cases and known defects and shows "Waiting for
   Claude" with the brief. In Claude Code (`--chrome`) with the FORGE MCP server, the user
   says "run my pending FORGE mission". Claude reads the brief, drives Chrome, submits
   results and screenshots. In FORGE they appear as pending review with a Claude badge; the
   user accepts, and the run counts. (Needs P1, P3.)
4. **Release documentation package.** "Prepare the release 2.4.1 sign-off pack." FORGE plans:
   summary report, defect register, RTM, release readiness. Shows previews, numbers from
   stored data with an "as of" time; the user edits the narrative, sets reviewed-by, and
   downloads a ZIP of PDF, DOCX and XLSX. (Needs P4.)
5. **Learning through real work.** On a generated boundary case, the learner picks "Teach me
   how". FORGE shows the field's limits, asks the learner to pick the boundary values, grades
   them with the existing BVA engine, then creates the cases. Skill progress updates from the
   graded answer, not from clicks. (Needs P7, reuses ADR 0025 grading.)

### D.7 Visual direction

Keep the dark control-center palette and type, but make the work surface calm: flat panels,
one accent colour for "FORGE is doing something", motion only for state changes (step
started, step done, approval needed). HUD effects, 3D bars and typing animation stay on the
Overview page behind the existing toggle, off by default for new users. Every status uses
text plus colour plus icon.

---

## E. Phase detail and exit criteria (Proposed)

| Phase | Milestones | Exit criteria |
| --- | --- | --- |
| P1 Mission engine | M26 durable runner, mission fields, control endpoints, SSE; M27 effect levels and autonomy policy, project settings, limits | A mission survives an API restart; pause, resume and cancel tested; policy matrix unit-tested; isolation matrix extended |
| P2 Workspace shell | M28 workspace home, composer (text, drop, browse), needs-you queue, five-item navigation; M29 mission view with SSE and context panels for existing data; capture to draft defect | Playwright journeys for drop-to-mission and approve-from-home at five widths; old routes still work |
| P3 Contract and Claude Assisted | M30 result provenance, review status, `tf_evidence`, JUnit XML import; M31 MCP server, access tokens, brief and submit tools, handoff UI | External results never change pass rates before acceptance (integration test); an MCP client test submits a result end to end; exercised with Claude Code on Parth's PC (with his approval) |
| P4 Requirements and Docs | M32 requirements ingest (MD, DOCX, PDF) and traceability; M33 document model, versions, HTML preview, Unicode PDF; M34 document types and ZIP package | Each document's numbers equal the report API's numbers (test); a regenerated version keeps the old one |
| P5 Model routing | M35 capabilities, content parts, routing and fallback, budgets, health | Fake-transport tests for vision refusal, fallback order and budget stop |
| P6 Native devices | DL1 to DL3 per ADR 0017, plus BlueStacks via ADB | Needs Parth's approval before installing anything on his PC |
| P7 Academy modes | M36 guided modes on generated artefacts, skill-based progress | Graded by existing rules; no XP for clicks |

Each milestone follows the repository rules: one PR, ADR for new decisions, the four status
documents updated, tests alongside code.

## F. Sources

- Repository `main` at `83ecea8`, files cited inline.
- `/mnt/project-files/# FORGE Ecosystem — Product Require.txt` and `... System Architec.txt`.
- Claude Code with Chrome: https://code.claude.com/docs/en/chrome
- BlueStacks ADB: https://support.bluestacks.com/hc/en-us/articles/23925869130381-How-to-enable-Android-Debug-Bridge-on-BlueStacks-5
- BlueStacks with Claude and Codex: https://www.bluestacks.com/blog/bluestacks-exclusives/bluestacks-claude-codex-setup-en.html
- NVIDIA NIM tool calling: https://docs.nvidia.com/nim/large-language-models/2.0.8/advanced-use-cases/tool-calling-and-mcp.html
