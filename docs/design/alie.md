# ALIE: Adaptive Locator Intelligence Engine. Audit, architecture and plan

- Status: AL1 (audit and plan) merged in PR #41; AL2 (core and normalized element model) Tested
- Date: 2026-12-08
- Requested by: Parth (8 Dec 2026, "Engineering Mission: ALIE")
- Decision record: [ADR 0034](../adr/0034-alie-independent-locator-engine.md)

ALIE finds a UI element again when the locator a test relied on stops working, explains how
sure it is, checks the replacement is safe, and refuses when it is not. It must run without
any AI key, outside any one automation framework, and as its own product. This document is
the audit Parth asked for before any code, the architecture that follows from it, and the
milestone plan.

## 1. Repository audit (8 Dec 2026, `main` at PR #40)

### 1.1 What the repository is

| Area | Today |
| --- | --- |
| Layout | uv workspace in `backend/` (Python 3.13): `packages/forge-core` (`forge_core`), and `src/` with `testforge` and `forge_app`. React 19 + TypeScript PWA in `frontend/` (pnpm, Vite, Vitest, Playwright). |
| Boundaries | `import-linter` (`backend/.importlinter`): `forge_app` -> `testforge` -> `forge_core`; neither lower layer imports a web framework. CI fails on a violation. |
| Data | PostgreSQL 18, async SQLAlchemy 2.1, Alembic. Tables prefixed `core_`, `tf_`, `app_`; workspace tenancy with `workspace_id`, Postgres RLS and a non-owner runtime role. |
| API | FastAPI under `/api/v1/w/{workspace_id}/...`, cookie sessions, CSRF header, typed TS client generated from OpenAPI with a CI drift check. |
| Intelligence | Deterministic native engine in `forge_core.engine` (Naive Bayes intents, entities, frame dialogue state, policy), knowledge full-text search, HTN-lite planner. |
| Agent harness | `forge_core.runtime`: runs, steps, approvals, audit events, background worker with leases (ADR 0032), tool effects `read / write_reversible / write_final / external` and autonomy levels (ADR 0033). |
| AI providers | `forge_core.providers`: provider-neutral `ModelProvider` contract, OpenAI-compatible and Anthropic adapters, encrypted workspace keys (Owner-managed), SSRF network guard, usage log (ADR 0021). |
| CI | Backend lint, format, mypy strict, import contracts, pip-audit, migrations up/down/check, pytest against Postgres; frontend lint, types, tests, build; Playwright e2e on the real stack; production image smoke test. |

### 1.2 Existing automation capabilities

| Capability | Where | Relevance to ALIE |
| --- | --- | --- |
| Playwright JSON report import, failure signatures, draft defects | `testforge/playwright`, ADR 0024 | Pattern for ingesting machine output into TESTFORGE with a person's review. ALIE healing reports will reach TESTFORGE the same way. |
| Flaky test detection from run history | `testforge/flakiness`, ADR 0029 | A healed step is a signal for flakiness analysis ("this test only passes because ALIE healed it"). Integration point, not shared code. |
| Test runs with results | `testforge` M15 | Where healing events attach in the Command Center. |
| Agent runtime approvals and audit | `forge_core.runtime` | The approval model (effects, "final steps always ask") is the same idea ALIE needs for destructive actions. ALIE cannot use the runtime directly: a Selenium test runs in the tester's process, not in the FORGE worker. |
| Device lab design (not built) | `docs/design/device-lab.md`, ADR 0017 (Proposed) | DL6 plans "candidate locators" derived from CDP accessibility trees and `uiautomator dump`. ALIE's normalized element model and fingerprint are exactly that; DL6 should reuse ALIE instead of building its own. |
| Selenium, Appium, Playwright execution | none | The MVP scope deferred them (product audit C6). ALIE does not change that: FORGE still does not orchestrate test runs. ALIE is a library the tester's own test code calls. |

### 1.3 Does self-healing already exist?

No. A search for `locator`, `self-heal`, `selenium`, `appium` and `fingerprint` across code
and docs finds only the device lab design's DL6 line and the product audit's note that
"no self-healing locators" exist yet. There is nothing to replace and nothing to migrate.

### 1.4 Architectural conflicts and how they are resolved

| # | Conflict | Resolution |
| --- | --- | --- |
| C1 | Parth wants ALIE "independently executable"; the repo's rule is three layers in one app. | ALIE is a **fourth, independent package** (`backend/packages/alie`), a sibling of `forge-core`, with no dependency on `forge_core`, `testforge` or `forge_app`. `testforge` may later import `alie` to read its reports; never the reverse. Enforced by new import contracts. |
| C2 | Healing must happen inside the running test (the WebDriver lives there), but FORGE's runtime, database and approvals live in the server. | ALIE runs **in the test process**. Its decisions are local and fast; its history is a local store; reports are files. TESTFORGE imports those reports later (like Playwright reports). A server round trip per failed `find` would add latency and a network dependency to every test. |
| C3 | The project uses PostgreSQL only (MVP scope ADR); ALIE needs persistence on a tester's laptop or CI runner with no FORGE server. | ALIE's store is a `HistoryStore` protocol. The first implementation is **SQLite via the standard library** (one file, no service, no extra dependency). This is a documented departure for the test-side library only; the FORGE app stays Postgres-only, and imported ALIE data will live in `tf_` tables in Postgres with RLS. |
| C4 | Coordinator's note: reuse the existing provider abstraction for the AI tier. `forge_core.providers` brings SQLAlchemy, cryptography and workspace-scoped, database-stored keys. | ALIE keeps its **own tiny `Reasoner` protocol** with the same shape (request, result, typed errors) and one OpenAI-compatible client (covers NVIDIA NIM, Groq, OpenRouter, Ollama and others). Keys come from the environment of the test run. When ALIE runs inside FORGE (a future server-side analysis of reports), `testforge` can wrap a `forge_core` `ModelProvider` as a `Reasoner` in about 20 lines, so the provider work is reused without coupling ALIE to the server. |
| C5 | Python version. The workspace pins 3.13; teams running Selenium suites often have 3.10–3.12. | AL2 ships `requires-python >=3.13,<3.14`, exactly what CI and the lock file cover, because claiming 3.11 or 3.14 support without testing it would be dishonest. Widening the range with a CI matrix is recorded as technical debt and planned for AL15. |
| C6 | Vocabulary: "missions" and "runs" already mean several things. | ALIE uses **healing attempt**, **candidate**, **match score**, **verdict** and **healing report**, none of which collide. |

### 1.5 Reusable modules and dependencies

- **Reused as ideas, not imports:** provider contract shape (`CompletionRequest`, typed
  `ProviderError` subclasses), effect classification and "final steps always ask" from ADR 0033,
  the SSRF guard's rules (private addresses off by default) for AI endpoints, failure-signature
  hashing from the Playwright import.
- **Reused as imports (later, in `testforge`):** test runs, defects, flakiness, reports and the
  Playwright import's review flow, for the Command Center integration milestone.
- **New third-party dependencies:** none in AL2. `selenium` (Apache-2.0, 4.54) arrives in AL3
  as an optional extra `alie[selenium]`; `playwright` and `Appium-Python-Client` (both
  Apache-2.0) as their own extras in AL12 and AL13. The core stays dependency-free.

### 1.6 Security, scalability and maintainability concerns

| Concern | Mitigation in the design |
| --- | --- |
| A "healed" locator clicks the wrong button (a false positive) and the test passes while the product is broken. This is the main risk of any self-healing tool. | Thresholds are conservative; uniqueness and identity checks are mandatory; ambiguity (two close candidates) is a refusal; destructive actions never heal automatically; every heal is reported, never silent; benchmark measures the false-positive rate and gates it. |
| Element data contains customer data (names, emails, order numbers in text). | Snapshots keep only what matching needs; text is length-capped; the AI tier redacts emails, numbers that look like cards or phone numbers, tokens and `value` of password fields, and is off by default. The local store is a file the tester controls. |
| API keys in test code or reports. | Keys only from environment variables; never stored, logged or written to reports. |
| Original tests silently rewritten. | ALIE never writes test source. It records suggestions; a person accepts them, and accepted mappings are stored separately and can be rolled back. |
| Overhead on passing tests. | Zero work on the happy path beyond a cheap fingerprint refresh that is sampled (configurable). Healing work only happens after a `find` fails. |
| Store growth. | History is bounded per element (last N successes, configurable); a compaction command. |
| Maintainability. | Pure functions for scoring and decisions; adapters behind one contract with a reusable contract test suite; mypy strict and ruff like the rest of the repo. |

## 2. Architecture

The proposed component tree in the mission is sound as a set of **responsibilities**. It is
built as modules in one library, not as services, because every step runs in-process within
milliseconds of a failed `find`. Where the mission lists separate components that are really
one function, they are merged.

```
alie/                         one installable package, zero required dependencies
  model.py                    ElementSnapshot (normalized element), Bounds, Platform, ScreenContext
  locators.py                 Locator (strategy + value), strategies per platform
  adapter.py                  AutomationAdapter protocol, Action, ElementHandle, AdapterError tree
  adapters/selenium.py        AL3   (alie[selenium])
  adapters/playwright.py      AL12  (alie[playwright])
  adapters/appium.py          AL13  (alie[appium])
  adapters/desktop/...        AL14  (decided then: WinAppDriver/FlaUI, AT-SPI, macOS AX)
  fingerprint.py              AL4   fingerprint from a snapshot, volatility detection, weights
  store/                      AL5   HistoryStore protocol, SQLite store, JSON export
  matching/                   AL6   deterministic: stored alternatives, attribute, text, structure
  confidence.py               AL7   explainable match score, bands, ambiguity rule
  healing.py                  AL8   the healing loop, levels 1 to 3, budget, result
  validation.py               AL9   identity, context, visibility, uniqueness, action policy, post-state
  learning.py                 AL10  weight and volatility updates from recorded outcomes
  ai/                         AL11  Reasoner protocol, OpenAI-compatible client, redaction
  report.py                   AL8/9 JSON (schema-versioned) and HTML/Markdown reports
  cli.py                      AL9   `alie report`, `alie history`, `alie approve`, `alie rollback`
  testing/                    FakeAdapter and the adapter contract suite (shipped for adapter authors)
```

### 2.1 Mapping the mission's components

| Mission component | Where it lives | Note |
| --- | --- | --- |
| Automation Adapter Layer | `adapter.py`, `adapters/` | One protocol; adapters normalize platform data into `ElementSnapshot`. |
| Element Inspector, Attribute Extraction | adapter `inspect()` and `snapshot()` | Extraction is adapter work; there is no separate inspector component. |
| Element Fingerprinting, Context Analysis | `fingerprint.py` | Context (ancestors, neighbours, position) is part of the fingerprint. |
| Locator Repository, Locator History | `store/` | One store; history is rows, not a second component. |
| Change Detection | `matching/` + report | "What changed" is the diff between the stored fingerprint and the chosen candidate; reported per attribute. |
| Alternative Locator Generation | `fingerprint.py` | Generates ranked stable locators for a snapshot (test id, accessibility id, id if not volatile, role+name, scoped XPath). |
| Similarity Matching, Deterministic Matching | `matching/` | Same thing. |
| Semantic Matching | `matching/semantic.py` (AL10/11) | Starts deterministic: synonyms and normalization ("Sign in" ~ "Log in") from a small lexicon. |
| Visual Matching | deferred, AL15 decision | Needs image processing (OpenCV or similar); only built if the benchmark shows deterministic matching fails cases visual matching would fix. |
| Optional AI Reasoning | `ai/` | Only for ambiguous candidates after Levels 1–2; never decides alone (Section 2.5). |
| Confidence Engine | `confidence.py` | |
| Self-Healing Engine | `healing.py` | |
| Validation Engine | `validation.py` | |
| Audit and Learning Engine | `store/` (audit rows) + `learning.py` | |
| Reporting and Analytics | `report.py`, `cli.py`; TESTFORGE pages later | |

### 2.2 The normalized element (AL2)

The core never sees a WebElement, a Playwright `Locator` or an Appium element. Adapters
return `ElementSnapshot`, which names concepts every platform has and keeps platform-specific
raw data in one place:

| Field | Web | Android | iOS | Desktop (Windows UIA) |
| --- | --- | --- | --- | --- |
| `kind` (normalized role) | ARIA role or tag | class (`android.widget.Button`) mapped | XCUIElementType mapped | ControlType mapped |
| `tag` (raw type) | tag name | class | type | ControlType |
| `text` | visible text | `text` | `label`/`value` | `Name` or value |
| `accessible_name` | computed name | `content-desc` | `label` | `Name` |
| `accessibility_id` | `data-testid` (configurable) | `content-desc` | `name` (accessibility id) | `AutomationId` |
| `native_id` | `id` | `resource-id` | none | `RuntimeId` (volatile) |
| `classes` | CSS classes | none | none | `ClassName` |
| `attributes` | other attributes | other XML attributes | other attributes | other properties |
| `path` | absolute XPath | hierarchy XPath | hierarchy XPath | tree path |
| `ancestors`, `neighbours` | short summaries | short summaries | short summaries | short summaries |
| `bounds`, `visible`, `enabled` | from the driver | from the driver | from the driver | from the driver |

Every field except `platform`, `kind` and the state flags is optional, so no adapter has to
invent DOM attributes that do not exist. Snapshots serialize to JSON with a schema version.

### 2.3 Healing flow (AL6–AL9)

1. The test calls `alie.act(locator, key="checkout.pay_button", action=click)` or
   `alie.find(locator, key=...)` (or uses the Selenium wrapper, which maps to the same two
   calls). The **key** is the stable name of the element in the test; without a key, ALIE
   derives one from the test id and the locator. **Who performs the action** is fixed by the
   call, the same on every path:
   - `act` always performs the action itself, whether the original locator worked or a
     replacement was healed, and the caller never repeats it. On the original-locator path no
     healing validation runs (the driver's own checks apply, as without ALIE).
   - `find` never performs an action. On the original-locator path it returns the driver's
     element, as without ALIE. On the healing path it returns a **read-only healed element**
     (text, attributes, state) and never the raw driver handle, because ALIE cannot judge an
     action it does not see: a later submit through a raw handle would bypass the
     destructive-action rule and the post-condition. Interacting with a healed element goes
     through `act`, which applies the full flow below. A caller who needs the raw handle must
     opt in explicitly per call; the report then marks the heal as unguarded.
2. If a person accepted a replacement for this key (an **override**, Section 2.6), ALIE tries
   the override first. If the override stops matching, the original locator is **not** trusted
   blindly: its match becomes a candidate that is scored and validated like any other, so an
   original that now points at a different element cannot slip through. Rolling the override
   back restores the original order. Then the adapter tries the locator. On success: return it, and (sampled) refresh the
   stored fingerprint. Done; no scoring.
3. On failure, **Level 1**: try stored alternative locators and previously successful
   locators, most recent first. Each hit is a candidate, still scored and validated.
4. **Level 2**: `inspect()` the screen, filter by compatible kind, score each element against
   the stored fingerprint with configurable weights, keep the top few.
5. **Level 3** (only if configured and still ambiguous): semantic lexicon, then optionally the
   AI reasoner to rank the top candidates with a short reason. It cannot raise a score above
   the deterministic band ceiling, and its call has a timeout and a budget.
6. **Confidence**: the best candidate's score, its margin over the runner-up, and the band.
7. **Verdict before any action**: the band, the ambiguity rule and the action policy decide
   first. `needs_approval`, `refused_ambiguous`, `refused_low_score`, `refused_destructive` and
   `not_found` stop here: nothing is clicked or typed, the suggestion is recorded, and the test
   fails with the report.
8. **Pre-action validation** (only for a candidate allowed to act): identity, context, visible
   and enabled, unique where uniqueness is expected. Any failure turns the verdict into a
   refusal, still before the action.
9. **Action, then post-condition**: the action runs; a post-condition supplied by the test
   checks the resulting state. It is optional in the 95–100 band and **required** in the
   80–94 band: without one, a candidate in that band is capped at `needs_approval` and nothing
   is done. A failed post-condition cannot undo the action, so the test fails at once, ALIE
   never retries with another candidate, and the report says the action may have taken effect. Only then is the verdict `healed`. A failed post-condition
   is recorded as `healed_then_failed`, and the healed locator is not reused automatically.
   Everything is recorded; the test continues only on `healed`.

### 2.4 Match score, not probability

The score is a weighted similarity in 0–100 with a per-dimension breakdown (text, attributes,
kind, context, structure, accessibility). It is called a **match score** everywhere and is not
presented as a probability. The mission's bands are the initial configuration:

| Score | Band | Behaviour |
| --- | --- | --- |
| 95–100 | auto | Heal, with standard validation |
| 80–94 | auto_verified | Heal only if enhanced validation (context and post-condition) passes |
| 60–79 | approval | Do not act; record a suggestion for a person |
| < 60 | refuse | Fail with a report |

Two extra rules the mission implies but does not state: **ambiguity** (if the runner-up is
within a configurable margin, default 10 points, the band drops to approval at best) and
**destructive actions** (always approval, whatever the score). The benchmark (AL15) checks
whether these bands separate correct from incorrect heals on real scenarios; they will be
adjusted from data, and the adjustment recorded.

### 2.5 AI stays optional and bounded

- Off by default. Enabled only by configuration plus a key in the environment.
- Called only when Levels 1–2 leave two or more candidates in the approval band or ambiguity.
- Receives redacted, minimal data: kinds, accessible names, short text, ancestor kinds; never
  cookies, URLs with query strings, input values or screenshots unless explicitly enabled.
- Its answer is advice: it may reorder candidates and supply a reason; validation still runs;
  it can never turn a refusal into an automatic heal on its own.
- Any provider error, timeout or budget stop falls back to the deterministic verdict.

### 2.6 Safety and test-script integrity

- ALIE never edits test files. Accepted replacements are stored as **overrides** keyed by
  element key, with the original locator kept; `alie rollback <key>` removes an override.
- Actions are classified: `read` (get text, visibility), `interact` (click, type, select),
  `destructive` (configurable list plus keyword rules: delete, remove, pay, purchase, confirm
  order, transfer, submit payment). Destructive actions never auto-heal.
- Every attempt stores: original locator, recovered locator, candidates with breakdowns,
  score, band, reason, validation result, outcome, duration, timestamp, ALIE version.

### 2.7 Command Center integration (later milestone, AL-I)

TESTFORGE imports ALIE healing reports (JSON, schema-versioned) like Playwright reports:
`tf_healing_events` linked to test runs, a "Healed steps" view with approve/reject that writes
back an overrides file the tester downloads or that ALIE pulls, and a flakiness signal. No
server dependency for ALIE itself.

## 3. Implementation plan

### 3.1 Components to reuse, create and refactor

- **Reuse:** CI pipeline, ruff/mypy/import-linter setup, uv workspace, docs process, the
  Playwright-import review pattern (AL-I), provider contract shape (AL11), local Chromium and
  chromedriver for tests (AL3).
- **Create:** the `alie` package and everything in Section 2; a dedicated test application
  (static HTML pages with numbered variants served by a tiny local server); benchmark harness.
- **Refactor:** nothing in existing code. Two documentation changes: DL6 in the device lab plan
  should use ALIE's element model and fingerprints; the roadmap gets an ALIE phase.

### 3.2 Milestones

Each milestone is one PR, merged when CI is green, with status recorded in
[IMPLEMENTATION_STATUS.md](../IMPLEMENTATION_STATUS.md).

| # | Milestone (mission phase) | Acceptance criteria |
| --- | --- | --- |
| AL1 | Audit, architecture and plan (Phase 1) | This document and ADR 0034 merged. |
| AL2 | Core: normalized element model, locators, adapter contract, fake adapter, contract suite (Phase 2) | Package installs with no dependencies; snapshots round-trip JSON; locator strategy/platform rules tested; FakeAdapter passes the reusable contract suite; import contracts forbid framework and FORGE imports in the core; mypy strict, ruff clean. |
| AL3 | Selenium adapter (Phase 3) | `alie[selenium]` extra; adapter passes the same contract suite against headless Chrome on the dedicated test app; adapter errors mapped; CI job runs it. |
| AL4 | Fingerprints (Phase 4) | Fingerprint from snapshot; volatility detection (generated ids, hashed classes) with tests; ranked stable alternative locators; weights in a config file. |
| AL5 | Store and history (Phase 5) | `HistoryStore` protocol; SQLite store with schema version and migrations; record success and failure; bounded history; JSON export. |
| AL6 | Deterministic matching (Phase 6) | Level 1 and Level 2 matchers with per-dimension scores; unit tests for each of the 15 scenario kinds on fake screens. |
| AL7 | Confidence (Phase 7) | Bands, ambiguity margin, explanation text and structured breakdown; tests on boundaries. |
| AL8 | Healing execution (Phase 8), suggest-only | `alie.find` and the Selenium wrapper find, score and report a replacement end to end on the test app, with a JSON report per attempt, but **never act on it**: healing that performs actions stays off until AL9's safeguards exist. |
| AL9 | Validation, audit, CLI (Phase 9) | The four pre-action validation checks and the action policy run before any healed action, and the post-state check runs after it (Section 2.3); `find` returns only read-only healed elements; **false-positive gate**: the scenario benchmark (AL6 fake screens plus the AL3/AL8 Selenium test app, all 15 scenario kinds) runs in CI and healing may act only while it shows zero wrong-element actions and every refusal scenario refused; only then can healing act; overrides and rollback; `alie report/history/approve/rollback`; human-readable report. **This completes the mission's Definition of Done ("ALIE 0.1").** |
| AL10 | Learning (Phase 10) | Weight and volatility updates from recorded outcomes, approvals and rejections; shown to change outcomes on replayed history without raising false positives. |
| AL11 | Optional AI (Phase 11) | Reasoner protocol, OpenAI-compatible client, redaction tests, timeout and budget, failure fallback tested with a fake server; off by default. |
| AL12 | Playwright adapter (Phase 12) | Contract suite passes; no core change. |
| AL13 | Appium adapter (Phase 13) | Contract suite passes against recorded `uiautomator` and XCUITest page sources; a live Android emulator run if one is available in CI. |
| AL14 | Desktop adapters (Phase 14) | Decide target (Windows UIA first is likely, since Parth uses Windows); contract suite on recorded trees. |
| AL15 | Benchmark, security and docs (Phase 15) | Benchmark enlarged (more variants per scenario, Playwright and Appium fixtures) with recovery rate, false-positive and false-negative rates, time, overhead and AI usage; the AL9 false-positive gate stays a CI requirement; threshold review from data; Python version matrix; user guide. |
| AL-I | Command Center integration | Import ALIE reports into TESTFORGE with review; after AL9, scheduled with Parth's other priorities. |

The benchmark harness starts small in AL6 (scenarios as fake screens) and grows with each
milestone, so false-positive behaviour is tested from the first matcher, not at the end.

### 3.3 Technical risks

| Risk | Likelihood | Impact | Response |
| --- | --- | --- | --- |
| False-positive heals | Medium | High | Conservative bands, ambiguity rule, destructive policy, benchmark gate on false-positive rate. |
| Weights overfit to our own test app | High | Medium | Scenarios cover structural variety; later, record real healing history from Parth's projects (with consent) before tuning. |
| Adapter differences leak into the core | Medium | Medium | Contract suite every adapter must pass; core import contract. |
| Selenium/driver version churn | Medium | Low | Optional extra with a lower bound; CI uses the runner's Chrome and chromedriver. |
| Mobile and desktop CI infrastructure (emulators, Windows runners) cost money or time | High | Medium | Recorded page sources for contract tests; live device runs only where free; anything paid needs Parth's approval. |
| Scope creep into a test runner | Medium | Medium | ALIE is a library and CLI, not a runner; it never schedules tests. |

## 4. AL2: what exists now

`backend/packages/alie` (import `alie`, version 0.0.1, no runtime dependencies):

| Module | Contents |
| --- | --- |
| `alie.kinds` | `Platform`, `ElementKind` (22 normalized kinds), `INTERACTIVE_KINDS`, and `kind_from_web/android/ios/uia` mappings |
| `alie.model` | `ElementSnapshot`, `ElementSummary`, `Bounds`, `ScreenContext` (`for_web` drops query and fragment), JSON with `schema: 1`, strict `from_dict` |
| `alie.locators` | `Strategy` (15), `Locator` with `parse`/`str`, `role=` locators, `PLATFORM_STRATEGIES` |
| `alie.adapter` | `AutomationAdapter[H]` protocol (find_all, snapshot, state, inspect, perform, screenshot, context), `Capability`, `Action`, `ElementState`, `Candidate`, and the `AdapterError` hierarchy |
| `alie.adapters` | Empty home for framework adapters (Selenium in AL3) |
| `alie.testing` | `FakeAdapter` over `FakeScreen` trees (`el(...)` builder; XPath and CSS subsets, stale handles, action hooks for navigation), `AdapterContract` suite and the web `contract_screen()` |

Decisions made while building it:

- The contract is synchronous (Selenium, Appium and desktop drivers are); an async adapter wraps.
- `find_all` returns an empty list for "nothing found". It raises only for a broken locator
  (`InvalidLocatorError`), an unsupported strategy (`UnsupportedLocatorError`) or a lost session
  (`AdapterUnavailableError`); all three are `AdapterError`s. Waiting is left to the test, so ALIE never hides a timing problem.
- `inspect` lists hidden and disabled elements too: refusing them is validation's job, and
  the report should show them as rejected candidates.
- Snapshots drop `value`, `style` and `on*` attributes and cap text, so a typed value never
  leaks through its own field's snapshot; the contract suite checks this for every adapter.
  Visible text is not redacted: a page that echoes typed input into another element's text,
  label, name or placeholder exposes it there. Redacting stored history and reports is a
  separate layer (AL5 and AL9), not something the snapshot can promise.
- **Secure-entry fields (requirement for AL3 onwards).** Each real adapter must recognise
  secure-entry elements (`input[type=password]`, Android `password=true`, iOS
  `XCUIElementTypeSecureTextField`, UIA `IsPassword`) and leave their text, name and value out
  of the snapshot and of every ancestor or neighbour summary, with a contract test per
  adapter. History and reports stay off until this holds.
- The fake adapter refuses XPath and CSS outside its documented subset instead of guessing,
  so a scenario can never pass because the fake was lenient.


Rules fixed now for the milestones that build on this contract (from the AL1 review):

- **Validate and act on the same handle.** `perform` takes the exact handle that validation
  checked. If the handle goes stale between validation and action, the healer re-finds and
  re-validates from the start or refuses; it never re-finds and acts on whatever comes back.
- **Indeterminate outcomes.** When an action's result is unknown (for example a timeout after
  the click was sent, or the post-condition cannot be read), the verdict is `indeterminate`.
  It is never replayed, never counted as a success and never learned from.
- **Overrides are not trusted blindly.** A stored override that resolves still goes through
  identity validation against the original fingerprint before any action, like any candidate.
  Healed `find` results stay read-only unless the caller explicitly asks for the raw handle;
  the original-locator path returns the driver's element, as without ALIE.
