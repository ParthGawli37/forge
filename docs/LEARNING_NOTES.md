# Learning notes

One section per milestone: what was built, why, how it works, key concepts, how it is
tested, what commonly goes wrong, exercises, and interview questions.

---

## M1: Repository, tooling and CI

**What.** A monorepo with a Python uv workspace (`forge-app`, `forge-core`), a Vite React
frontend, Docker Compose Postgres, pre-commit hooks and GitHub Actions CI.

**Why.** One repository keeps API and UI changes in one PR. A separate `forge-core` package
makes "FORGE CORE is independent" something a tool checks, not a promise.

**How.** `backend/pyproject.toml` is both the workspace root and the app package;
`[tool.uv.sources] forge-core = { workspace = true }` installs the core package in editable
mode. `uv.lock` pins every version; CI runs `uv sync --locked` so a stale lockfile fails.
import-linter reads `backend/.importlinter` and fails if a forbidden import exists anywhere in
the import graph, including indirect ones.

**Concepts.** Lockfiles and reproducible builds; editable installs; static import analysis;
CI service containers; LF line endings via `.gitattributes`.

**Testing.** Smoke tests that both packages import; a deliberate forbidden import proved the
boundary check fails.

**Common failures.** Forgetting to commit the lockfile; CRLF line endings from Windows editors
breaking shell scripts; running `uv run` outside `backend/` so the project is not found.

**Exercises.**
1. Add `import forge_app` to a file in `forge_core` and run `uv run lint-imports`. Read the output, then revert.
2. Change a dependency version in `pyproject.toml` without running `uv lock` and see `uv sync --locked` fail.

**Interview questions.**
- Why a modular monolith rather than microservices for an early-stage product?
- How would you enforce architectural boundaries in a Python codebase?
- What does a lockfile guarantee, and what does it not?

---

## M2: Backend core

**What.** FastAPI app factory, pydantic-settings, async SQLAlchemy engine and sessions,
Alembic migrations, a single error shape, request ids with JSON logs, and a health check.

**Why.** These patterns are copied by every later feature, so they are fixed first. Async
suits later LLM streaming and agent status updates (ADR 0002).

**How.** `create_app(settings)` builds the app; its lifespan creates one engine (connection
pool) and disposes it at shutdown. `get_session` yields one `AsyncSession` per request;
services commit explicitly and anything else rolls back. Exception handlers turn every error
into `{"error": {"code", "message"}}`. A pure ASGI middleware sets a request id in a
`ContextVar`, which the JSON log formatter reads, so every line from one request shares an id.

**Concepts.** App factory pattern; dependency injection in FastAPI; connection pooling;
ASGI middleware vs `BaseHTTPMiddleware`; `ContextVar` for per-request state in async code;
migration naming conventions; `alembic check` for drift.

**Testing.** Unit tests build the app without its lifespan (no database). Integration tests
run the lifespan against real Postgres. The 503 path is tested with an unreachable port.

**Common failures.** Forgetting `await` (mypy strict catches most); lazy-loading a
relationship in async code (raises `MissingGreenlet`); autogenerate missing a model because it
was not imported in `forge_app/models.py`; leaking exception text in 500 responses.

**Exercises.**
1. Add a route that raises `ConflictError` and check the response shape.
2. Stop Postgres and call `/api/v1/health`. Find the warning in the logs by request id.

**Interview questions.**
- Why use an app factory instead of a module-level `app`?
- How do you correlate logs for one request in an async web service?
- What does `expire_on_commit=False` change, and why does it matter in async SQLAlchemy?
- How do you make database migrations safe in CI?

---

## M3: FORGE CORE provider contract and boundaries

**What.** `forge_core.providers` defines the provider-neutral types (`Message`,
`CompletionRequest`, `CompletionResult`, `Usage`, `ModelInfo`), an error hierarchy, and the
`ModelProvider` protocol. `forge_core.testing.FakeProvider` is an offline test double. The code
is now three top-level packages, `forge_app` → `testforge` → `forge_core`, held in that order by
an import-linter *layers* contract, with web frameworks kept out of the lower two. The shared
SQLAlchemy `Base` moved into `forge_core.db`, because FORGE CORE owns tables of its own.

**Why.** Every external model (Anthropic, OpenAI-compatible, Gemini, Ollama, ...) must fit one
contract so FORGE CORE never depends on a vendor, and the native engine can take over when a
provider fails (SAD section 4). See ADR 0003.

**How.** `ModelProvider` is a `typing.Protocol`: any class with the right methods satisfies it,
with no inheritance. mypy checks it statically; `@runtime_checkable` allows `isinstance` for
method presence. Adapters raise only `ProviderError` subclasses, so callers have one thing to
catch: `ProviderAuthError` means the user must fix their key, `ProviderUnavailableError` means
try later or fall back.

**Concepts.** Structural typing (protocols) vs nominal typing (abstract base classes); the
adapter pattern; frozen dataclasses for immutable value objects; test doubles (fakes vs mocks);
layered architecture and why a domain package should not know about HTTP.

**Testing.** Unit tests for the fake provider's behaviour, the error hierarchy, request
validation and immutability. A draft PR with a deliberate forbidden import showed CI failing.

**Common failures.** `isinstance` with a runtime-checkable protocol only checks that methods
exist, not their signatures; leaking vendor-specific fields into shared types; catching bare
`Exception` around provider calls and hiding bugs.

**Exercises.**
1. Write a `ReversingProvider` that returns the last message reversed and type it as `ModelProvider`.
2. Remove `complete` from `FakeProvider` and see what mypy and the runtime check each report.
3. Add `import fastapi` inside `src/testforge/__init__.py`, run `uv run lint-imports`, read which contract breaks, revert.

**Interview questions.**
- Protocol or abstract base class: when would you choose each?
- How would you design a fallback when an LLM provider is down or rate limited?
- Why should provider errors be normalised into your own exception types?
- What is the difference between a *forbidden* and a *layers* import contract?

---

## M4: Authentication

**What.** Register, log in, log out and "who am I" endpoints; `app_users` and `app_sessions`
tables; Argon2id password hashing; opaque session tokens in an httpOnly cookie; CSRF header
middleware; per-IP and per-email rate limits; integration tests that each run in a rolled-back
transaction.

**Why.** Cookie sessions are revocable and invisible to JavaScript, which removes the two main
JWT weaknesses for a first-party web app (ADR 0004). Argon2id is the current recommendation for
password storage because it is memory-hard, which makes GPU guessing expensive.

**How.** On login the service verifies the password (or a dummy hash when the email is unknown,
so timing matches), creates a random 256-bit token, stores its SHA-256 with an expiry, and the
router sets the raw token as the `forge_session` cookie. `current_user` hashes the cookie value
and looks up a live session joined to an active user. Logout deletes the row. The CSRF
middleware rejects POST, PUT, PATCH and DELETE under `/api/` without the `X-Forge-CSRF` header.

**Concepts.** Password hashing vs encryption; salts (built into Argon2 hashes); timing attacks and
user enumeration; httpOnly, Secure and SameSite cookie flags; CSRF and why custom headers stop it;
sliding-window rate limiting; testing with transactions and savepoints.

**Testing.** Integration tests exercise every path through HTTP: register, duplicate email (any
case), validation, login, identical errors for wrong password and unknown email, logout and
replaying the stolen cookie, expired sessions, deactivated users, missing CSRF header, and the
11th failed login returning 429 with `Retry-After`. Database checks confirm only hashes are
stored. Unit tests cover hashing, tokens and the limiter with a fake clock.

**Common failures.** A Secure cookie silently not sent over plain http in development
(`SESSION_COOKIE_SECURE=false` locally); storing raw tokens; returning different errors for
"no such user" and "wrong password"; forgetting the CSRF header in a new frontend call; rate
limits that only key on IP (one attacker, many accounts) or only on account (many IPs).

**Exercises.**
1. Log in with curl, copy the cookie, log out, then replay the cookie. Explain the 401.
2. Change the login limiter to 3 attempts and watch which test fails, then revert.
3. Write a test proving that a user's password hash is upgraded when Argon2 parameters rise.

**Interview questions.**
- Sessions or JWTs for a single-page app, and why?
- How do you prevent user enumeration through a login form?
- What do `HttpOnly`, `Secure` and `SameSite=Lax` each protect against?
- How does a custom request header defend against CSRF?
- Why store a hash of the session token rather than the token itself?

---

## M5: Workspaces and tenancy

**What.** Workspaces and memberships (Owner, Member); a personal workspace for every new
account; `/w/{workspace_id}` routes behind a `WorkspaceCtx` dependency; member management with a
last-Owner guard; the plumbing for Postgres row-level security (a per-transaction setting and a
runtime database role that owns nothing); and an isolation harness that fails when a new tenant
route has no isolation test.

**Why.** Every team product needs a tenant boundary, and adding one later means migrating every
table and query (MVP ADR-003). Enforcing it twice, in code and in the database, means one missed
filter does not leak data (ADR 0005).

**How.** `workspace_context` loads the membership for the path's workspace and the current user,
returns 404 if there is none, and calls `set_workspace()`, which runs
`set_config('app.workspace_id', ..., true)`. Because `true` makes the setting transaction-local,
an `after_begin` listener re-applies it to each new transaction on the session. RLS policies (M6)
compare each row's `workspace_id` with that setting. The API connects as `forge_app`, which has
data privileges only; table owners bypass RLS, so the owner role is used only for migrations.

**Concepts.** Multi-tenancy models (shared schema, schema per tenant, database per tenant);
row-level security and why owners bypass it; Postgres default privileges; transaction-local
settings; 404 vs 403 for authorisation; invariant guards such as "at least one Owner".

**Testing.** Integration tests for registration's workspace, creating and listing, adding,
promoting, demoting and removing members, Member restrictions, leaving, and the last-Owner
rule. The isolation matrix sends every workspace route as a non-member and expects 404 with
nothing changed; a meta-test walks the app's routes and fails if one is missing. Two tests guard
the RLS plumbing: the setting survives a commit, and the runtime role owns no tables and cannot
bypass RLS.

**Common failures.** Returning 403 to non-members (leaks existence); `SET LOCAL` lost after a
commit; the API connecting as the table owner so RLS silently does nothing; forgetting the
isolation case for a new route (the meta-test catches it); demoting the only Owner.

**Exercises.**
1. Add a new route under `/w/{workspace_id}` without an isolation case and run the tests.
2. In `psql`, connect as `forge_app` and try `CREATE TABLE x (id int);`. Explain the error.
3. Remove the `after_begin` listener and see which test fails.

**Interview questions.**
- Compare shared-schema, schema-per-tenant and database-per-tenant multi-tenancy.
- Why do table owners bypass row-level security, and how do you design around it?
- Should a request for another tenant's resource return 403 or 404? Why?
- How do you make sure every new endpoint is covered by authorisation tests?

---

## M6: Projects, suites and test cases

**What.** TESTFORGE's first data: projects, suites and test cases with ordered steps, priority
and status; filters, pagination; Postgres row-level security on all three tables; domain errors
in FORGE CORE; and an isolation matrix that attacks all 20 workspace routes two ways.

**Why.** PRD criterion 7. Placing services in `testforge` (no web code) and routers in
`forge_app` keeps the QA product reusable and testable without HTTP (ADR 0006).

**How.** A request hits a router in `forge_app/api/testforge.py`, which gets `WorkspaceCtx`
(membership check plus the RLS setting) and calls `testforge.service`. The service filters by
workspace id, checks domain rules (a case's suite must be in the same project) and commits.
Underneath, composite foreign keys and RLS policies refuse anything that slips through.
`forge_core.errors` exceptions become 404, 409 or 422 in the app's error handler.

**Concepts.** Defence in depth; composite foreign keys; `ON DELETE CASCADE` vs `SET NULL (col)`;
RLS `USING` vs `WITH CHECK`; why `current_setting(..., true)` can return `''`; PEP 695 generics;
expired attributes and `refresh()` in async SQLAlchemy; offset vs keyset pagination.

**Testing.** CRUD and rule tests through HTTP. The isolation matrix sends every route as an
outsider using Alice's workspace URL, then using Bob's own workspace URL with Alice's ids, and
checks nothing of Alice's changed. RLS tests run SQL with no `WHERE` clause as the API's role and
prove only the current workspace's rows are visible, nothing is visible without a setting, and
inserting into another workspace is refused.

**Common failures.** `MissingGreenlet` when returning an object whose `updated_at` was set by
the database (this happened while building M6; fixed with `refresh`); `''::uuid` errors in RLS
policies without `NULLIF`; forgetting `WITH CHECK`, which lets rows be written into another
tenant; a migration that imports code which later changes.

**Exercises.**
1. Remove `await db.refresh(project)` from `update_project` and run the tests. Read the error.
2. Drop the `WITH CHECK` clause in a scratch migration and see which RLS test fails.
3. Add a `GET /w/{workspace_id}/projects/{project_id}/stats` route and follow the meta-test's
   instructions until it passes.

**Interview questions.**
- How would you guarantee at the database level that a child row belongs to the same tenant as
  its parent?
- What is the difference between RLS `USING` and `WITH CHECK`?
- Where should domain errors be defined so that a domain package stays framework-free?
- When does offset pagination become a problem, and what replaces it?

## M7: Frontend and installable PWA

**What.** A React 19 + Vite PWA: login and register, a signed-in layout with a workspace
switcher, projects list and create, a project page with suites and a status-filtered test-case
table, and a test-case editor with ordered steps. A typed API client generated from the backend,
and a service worker that caches only the app shell.

**Why.** PRD criteria 7 and 10. Generating types from OpenAPI means the compiler catches API
changes; workspace-first cache keys and logout clearing the cache stop data leaking between
workspaces or users on one device (ADR 0007).

**How.** `main.tsx` renders `App`, which provides a `QueryClient` and the router (`router.tsx`).
`/w/:workspaceId` renders `AppLayout`, which loads `/auth/me`: no session → `/login`; unknown
workspace → the first one you belong to. Pages call `api.GET/POST/PATCH/DELETE` with path
parameters typed from `schema.d.ts`, `unwrap` turns error bodies into `ApiError`, and mutations
invalidate the matching query keys. The editor keeps a local draft, drops blank steps, and sends
steps in display order.

**Concepts.** Server state vs client state; query keys and invalidation by prefix; why the session
cookie is httpOnly (XSS cannot read it) and why that needs a CSRF header; route guards with
`<Navigate>`; React `key` to reset form state; service worker precache vs runtime caching;
web app manifest and maskable icons; contract-first types from OpenAPI.

**Testing.** Vitest with jsdom and Testing Library render the real route table in a memory router
with `fetch` stubbed per test; unmatched requests throw, so a test cannot pass by accident.
Tests cover the auth guard (signed out, signed in, foreign workspace), the login request body and
CSRF header, backend error display, editor step order, and the query-key rule. Then the built app
was driven in Chromium against uvicorn and Postgres.

**Common failures.** openapi-fetch captures `fetch` when the client is created, so stubbing
`globalThis.fetch` later does nothing (fixed by passing a wrapper); Node's `Request` rejects
relative URLs (fixed with `location.origin` as base URL); Workbox `RegExp` routes match the full
URL, so `/^\/api\//` never matched (fixed with a pathname function); forgetting to invalidate
filtered lists after a write leaves stale tables.

**Exercises.**
1. Rename a field in `ProjectRead` in the backend, run the export and `pnpm gen:api`, and read the
   TypeScript errors.
2. Change `queryKeys.members` to start with `'members'` and watch the query-key test fail.
3. Build, open DevTools → Application, and confirm no `/api/` response is in Cache Storage.

**Interview questions.**
- Why might a PWA deliberately not cache API responses?
- What does an httpOnly cookie protect against, and what does it not?
- How do you stop a cache from showing one tenant's data to another in a SPA?
- What is the difference between precaching and runtime caching in a service worker?

## M8: End-to-end test, security headers, architecture map

**What.** Security headers on every API response, a strict Content Security Policy for the SPA,
a Playwright journey that runs in CI against the real stack, and `docs/ARCHITECTURE.md`.

**Why.** Unit and integration tests prove parts; only a browser test proves the built app, the
API, cookies, CSP and Postgres work together. Headers are cheap defence against clickjacking,
MIME sniffing, private data in caches, and script injection (ADR 0008).

**How.** `SecurityHeadersMiddleware` wraps `send` and adds headers on `http.response.start`, so
even CSRF rejections and error responses carry them. `vite.config.ts` exports one `CSP` used by
`vite preview`. `playwright.config.ts` starts uvicorn and the preview server, then
`e2e/journey.spec.ts` drives Chromium. The CI job creates the runtime role, migrates, and runs it.

**Concepts.** Pure ASGI middleware and why it beats `BaseHTTPMiddleware` here; CSP directives
(`default-src`, `script-src`, `frame-ancestors`, `connect-src`); HSTS and why only over TLS;
`Cache-Control: no-store` for private JSON; COOP and CORP; Playwright web servers, browser
contexts as separate users, `expect.poll`.

**Testing.** Unit tests check headers on a 200, a 404 and a CSRF 403, HSTS only in production, and
the docs exception. The e2e journey fails on any page error or console error, which is how a CSP
violation shows up. The isolation test opens Alice's project URL as Bob and checks the API says 404.

**Common failures.** Setting headers in a `BaseHTTPMiddleware` misses responses produced by an
outer middleware; a CSP that blocks Swagger UI's CDN; `getByLabel('Password')` matching two
fields; e2e tests that depend on data from an earlier run (use unique emails).

**Exercises.**
1. Add `<script>console.log(1)</script>` to `index.html`, build, and run `pnpm e2e`. Read the
   CSP error that fails the test.
2. Move `SecurityHeadersMiddleware` inside `CsrfHeaderMiddleware` and see which unit test fails.
3. Write an e2e test for deleting a project and checking it disappears from the list.

**Interview questions.**
- Why is a CSP without `'unsafe-inline'` a strong defence against XSS, and what breaks when you
  adopt one?
- What does `frame-ancestors 'none'` protect against, and how does it relate to
  `X-Frame-Options`?
- Why should HSTS not be sent over plain HTTP in development?
- What belongs in an end-to-end test, and what should stay in integration tests?

## M9: Conversation, memory and dialogue state

**What.** FORGE's native engine can hold a conversation: it understands core requests with
rules, asks for missing information, keeps the frame between messages, remembers facts about
you and forgets them on request. Conversations live in `core_` tables with RLS, private to you.

**Why.** PRD criterion 3 (conversational context) and FR-04 (memory), done without any model
(MVP-001, ADR 0009). It is also the skeleton every later engine milestone plugs into.

**How.** `POST /w/{ws}/conversations/{id}/messages` → `conversation.service.send_message` locks
the conversation, loads preferences and the stored `DialogueState`, calls `Engine.respond`, applies
the returned effects, writes the user message and the reply (with intent, confidence, trace) and
saves the new state. `Engine.respond`: clean the text → cancel check → rule match over all skills
→ if a question is pending and the message is not a strong new request, fill the slot → if a
required slot is missing, open a frame and ask → otherwise run the skill.

**Concepts.** Frame-based (slot-filling) dialogue management; intents, slots and prompts; pure
core with effects ("functional core, imperative shell"); optimistic vs pessimistic locking
(`SELECT ... FOR UPDATE`); versioned JSON state; per-user privacy inside a tenant.

**Testing.** Engine tests drive multi-turn conversations in memory, round-tripping state through
JSON like the database. Integration tests prove the pending question survives between HTTP
requests, memory crosses conversations, another workspace member sees nothing, and the isolation
matrix covers the 7 new routes. A new RLS meta-test fails if any future workspace table lacks a
policy. Playwright checks the same in a browser.

**Common failures.** Two things on `app.state` with the same name (the DB engine and the
assistant engine collided while building this); matching patterns on lower-cased text and losing
the user's capitalisation; Playwright typing into the old input while React remounts the page.

**Exercises.**
1. Add a `Joke` skill with one pattern and one template; check `help` lists it.
2. Make `Remember` refuse values over 100 characters with a clarifying question.
3. Write a test where a message arrives with an old state version and check the engine recovers.

**Interview questions.**
- What is a dialogue frame, and how does slot filling decide what to ask next?
- Why return effects from the engine instead of letting skills write to the database?
- How do you stop two concurrent requests from corrupting conversation state?
- How would you keep users' memories private inside a shared workspace?

## M10: Understanding without a model

**What.** FORGE now understands paraphrases, not just fixed commands: it finds entities
(project names, statuses, numbers, quoted text), classifies intent with a hand-written Naive
Bayes classifier, asks "did you mean 1 or 2?" when unsure, resolves "it" to the project being
discussed, and answers QA questions about your projects. CI fails if accuracy on held-out
sentences drops below 90% (95% today).

**Why.** PRD criterion 2 and MVP-001: real native intelligence that can be inspected, tested
and explained, with honest limits (ADR 0010).

**How.** `Engine.understand`: `extract()` entities → anchored rules → replace entities with
`{project}`-style placeholders → `NaiveBayes.rank()` → policy (coverage, ACCEPT 0.5, MARGIN 2×,
CLARIFY 0.3). The TESTFORGE pack's skills read data through `TestforgeReader`, given to them per
turn by the app in `build_env()`, together with the workspace's project names as a vocabulary.

**Concepts.** Bayes' rule; multinomial Naive Bayes and the independence assumption; Laplace
smoothing; log-sum-exp; stemming; bigrams; delexicalisation; gazetteers; precision/recall
trade-off of a confidence threshold; held-out evaluation and data leakage; out-of-scope
detection.

**Testing.** Unit tests for tokens, posteriors summing to 1, entity overlap rules, clarification
round trip and out-of-scope. Integration tests ask real questions over HTTP, including slot
filling ("Which project?" → "Checkout") and a reference ("in it"), and check another workspace's
project names never appear. The eval gate runs in CI with a per-intent report.

**Common failures.** A naive stemmer that turns "cases" into "cas"; a threshold that is too high
when there are many intents (probability spreads out); tuning on the eval set until it stops
measuring anything; vocabulary terms overlapping ("Checkout" inside "Checkout v2").

**Exercises.**
1. Run `uv run python scripts/eval_intents.py`, pick a miss, and fix it by adding a training
   sentence that is *not* the eval sentence. Did anything else break?
2. Set `MARGIN = 1.0` and rerun the eval. Which errors appear?
3. Add 10 new eval sentences you have never shown the engine and measure honestly.

**Interview questions.**
- Why does Naive Bayes work well on short texts despite its independence assumption?
- What is Laplace smoothing and what happens without it?
- How would you detect that a message is out of scope?
- What is data leakage in evaluation, and how does this repo guard against it?

## M10b: Responsive layout on every screen

**What.** FORGE adapts to phones (320px up), tablets, laptops and large screens: a Menu button
on phones, tables that turn into cards, wide controls easy to tap, and readable line lengths on
big monitors. CI checks every page at five widths.

**Why.** Parth's requirement; an installed PWA lives on phones (ADR 0011).

**How.** `src/index.css` has breakpoints at 640, 1024 and 1600px. `Layout.tsx` adds a top bar
whose Menu button toggles the nav; the open state is tied to the current path so navigating
closes it without an effect. The test-case table carries `data-label` on each cell, which CSS
shows as a label in card mode. Playwright runs `responsive.spec.ts` in five projects after a
`seed` setup project creates one account and saves its cookies (`storageState`).

**Concepts.** Breakpoints and content-first design; `minmax(0, 1fr)` and why grid/flex items
overflow without `min-width: 0`; touch target guidance (44px); `aria-expanded`; Playwright
projects, dependencies and storage state; checking layout by geometry (`scrollWidth`).

**Testing.** For each page and width: no element extends past the viewport, navigation works
(Menu on phones, sidebar elsewhere), and on touch devices every control is at least 44px.
Screenshots are attached to the HTML report.

**Common failures.** Flex/grid children refusing to shrink (the step editor overflowed at
320px until `min-width: 0`); `getByText` matching a hidden nav link; setting state in an effect
to close a menu (lint flags it; derive it instead); one sign-up per test hitting the rate limit.

**Exercises.**
1. Remove `min-width: 0` from `.steps li` and run `pnpm e2e --project=phone-small`.
2. Add a 1024px "small laptop" project and see whether anything breaks.
3. Add a new page to `PAGES` and make it pass at every width.

**Interview questions.**
- How do you test responsiveness automatically, and what can't automation judge?
- Why do flex items overflow their container, and how do you fix it?
- What makes a touch target accessible?

## M11: Knowledge base and retrieval

**What.** FORGE answers QA questions ("what is boundary value analysis?") by finding the best
section of an original article and quoting it with a citation. A Knowledge page lets you
browse and search the same articles.

**Why.** PRD criterion 4, and the native engine's rule: answer from curated content, never
invent (MVP ADR-001, ADR 0012).

**How.** Articles are Markdown files in `testforge/knowledge/articles/`. At startup
`forge_app.knowledge.sync_knowledge` parses them (`forge_core.knowledge.corpus`) and upserts
them (`sync.py`), splitting each into chunks at `##` headings. Postgres keeps a generated
`tsvector` per chunk. `search.py` tries an alias match, then an AND full-text query, then an
OR query over rare words only. The `ask_knowledge` skill quotes the top chunk.

**Concepts.** Inverted indexes and GIN; stemming and stopwords (`to_tsvector('english', ...)`);
`plainto_tsquery` vs `to_tsquery`; weighting with `setweight`; `ts_rank_cd` (cover density);
`ts_headline` snippets; document frequency and why common words are weak evidence (the idea
behind IDF); generated columns; advisory locks; idempotent sync by content hash; precision vs
recall; top-k evaluation.

**Testing.** Unit tests for parsing, chunking, query preparation and the skill (with a fake
searcher). Integration tests for sync (idempotent, update, delete), search (no noise on
unknown topics), the API (auth, 404, 422) and the assistant. A retrieval gate: 40 questions,
expected article in the top 3 at least 90% of the time. Vitest checks the Markdown renderer
never produces HTML from article text.

**Common failures.** A generic word ("test") matching everything in OR mode; a log `extra`
key that clashes with a `LogRecord` attribute (`created`) crashing at startup; a float bound
parameter silently cast to an integer by the driver (fixed with `CAST(:share AS float8)`);
startup work that stops the app booting when the database is briefly down; a stale dev server
reused by Playwright making new tests fail.

**Exercises.**
1. Run `uv run pytest tests/integration/test_knowledge.py -s` and read the eval output.
2. Add a question to `tests/eval/knowledge.jsonl` that fails, then fix it with an alias, not by
   editing the question.
3. Write a new article (front matter, two `##` sections) and restart: watch the sync log.
4. In `psql`, run `SELECT ts_debug('english', 'Flaky tests fail randomly');` and explain each
   lexeme.

**Interview questions.**
- How does full-text search differ from `LIKE '%term%'`?
- What are stemming and stopwords, and when do they hurt?
- How would you measure whether a search change made results better?
- When would you choose embeddings over lexical search, and what do they cost?
- Why must a startup task be idempotent when several instances start at once?

## M12: Test-design techniques

**What.** FORGE generates boundary values, equivalence partitions, pairwise combinations,
decision tables and risk scores, from the assistant ("boundary values between 18 and 65"),
from the API, and on the Test design page.

**Why.** These techniques are core QA skills and the heart of FORGE's own intelligence: exact,
explainable answers with no model involved (ADR 0015).

**How.** `testforge/techniques/` holds pure functions. `assistant/design.py` wraps them as
skills (an anchored regex for exact phrasing, classifier training for the rest).
`forge_app/api/techniques.py` exposes them with bounded Pydantic inputs.

**Concepts.** Two- vs three-point BVA; why the step depends on precision; partitions and
representatives; combinatorial explosion; all-pairs coverage and why most defects involve one
or two factors; IPOG (grow by columns, then add rows for missing pairs); decision tables and
2^n rules; risk = likelihood x impact; `Decimal` vs float; validating input size to bound work.

**Testing.** Exact expected values for BVA and partitions, including decimal steps and a
one-value range. Pairwise is checked by an independent verifier (`uncovered_pairs`), not by
comparing to a stored answer, plus a size bound against the known optimum. API tests check
auth, outputs and 422 messages; Playwright drives the page.

**Common failures.** Float steps (0.1 + 0.2 != 0.3); duplicate values when min == max; a
greedy algorithm that changes output with dict order (fixed tie-breaks prevent it); a topic
word ("pairwise") pulling a request into the knowledge skill.

**Exercises.**
1. Ask "boundary values between 0.50 and 9.99" and explain each value.
2. Run pairwise for 5 parameters with 3 values each; compare rows to 3^5.
3. Write a test that proves a decision table has no duplicate rules.
4. Add a post-pass that removes pairwise rows whose pairs are all covered elsewhere.

**Interview questions.**
- Why test min-1, min, max, max+1 rather than random values?
- When is pairwise testing not enough?
- How many rules does a decision table with 5 conditions have, and how do you reduce them?
- How do you prioritise testing when time is short?

## M10c: A control center that makes QA feel like progress

**What.** A dark control-center look; mission control as the home page (stat tiles, a 3D bar
chart you can rotate, a readiness ring, missions, a hero card with level and rank); live
feedback while writing a case; a Ctrl+K command palette; and a Capture button that grabs a
screenshot, lets you mark it up and copies a ready-made bug report.

**Why.** Parth found the UI boring. Testing is repetitive work; visible progress and quick
feedback keep people engaged, as long as every number is real and nothing blocks the work
(ADR 0013).

**How.**
- `features/dashboard/stats.ts`: pure functions turn test cases into totals, readiness, XP,
  level (level n needs 50·n² XP), missions and case strength.
- `projection.ts` + `Bars3D.tsx`: rotate each 3D point around Y then X, divide by depth for
  perspective, draw box faces far-to-near (painter's algorithm), pick the hovered face with a
  point-in-polygon test. Lazy-loaded with `React.lazy`.
- `palette/`: a `<dialog>` with a combobox and listbox; `fuzzyScore` ranks subsequence matches.
- `capture/`: `getDisplayMedia` → `<video>` → one frame on a canvas → data URL; annotations are
  a list of shapes repainted on every change; export with `toBlob` / `toDataURL`.
- `components/fx/`: toasts in an `aria-live` region, confetti on a fixed canvas,
  `useReducedMotion` built on `useSyncExternalStore`.

**Concepts.** Perspective projection and painter's algorithm; hit testing; derived state vs
stored state; `useSyncExternalStore` for browser APIs; `prefers-reduced-motion`; CSP and why
React's `style` prop is allowed (CSSOM) while inline `style=""` in HTML is not; ARIA combobox
pattern; why animations that scale elements break size measurements.

**Testing.** Unit tests for the maths and pure logic; component tests render the real routes
with a mocked API (dashboard numbers, palette navigation, capture fallback, celebration toast);
Playwright checks every page at five widths with the real backend. The count-up shows animated
digits but exposes the final value to assistive tech, which is also what tests read.

**Common failures.** A Playwright route glob `**/api/**` also caught Vite's `/src/api/*.ts`
modules and left a blank page; a visually hidden `<table>` still widened the page (tables ignore
`width: 1px`, so wrap them); an entry animation with `scale(0.98)` made 44px controls measure
43px mid-animation; SVG icons without a size render huge.

**Exercises.**
1. Add a "Defects found" mission once M16 lands, with a unit test first.
2. Make the 3D chart show suites instead of status when there is one project.
3. Add a Playwright test for capture using a fake media stream
   (`--use-fake-device-for-media-stream`).

**Interview questions.**
- How would you draw a 3D chart without WebGL? What are the limits of the painter's algorithm?
- When should gamification be stored on the server and when can it be derived?
- How do you keep animation accessible?
- Why might a strict CSP block `blob:` images, and how did this feature work around it?

---

## DL0: Device lab design

**What.** A design for testing websites and Android apps inside FORGE: a real browser and
devices on the tester's PC, streamed into a FORGE page, with element capture and drafts.

**Why.** Parth wants manual mobile testing on a PC without Android Studio. The PRD's local agent
(FR-09) is the safe way for a web app to touch a computer.

**How.** See [design/device-lab.md](design/device-lab.md): a local agent with a control plane
through the backend and a stream plane on 127.0.0.1, CDP screencast for the browser, ADB plus the
scrcpy server and WebCodecs for Android, a headless emulator installed with command-line tools.

**Concepts, exercises and interview questions.** Section 12 of the design doc: ADB, emulators vs
simulators, hypervisors, H.264 and WebCodecs, CDP, back-pressure, DNS rebinding, Origin checks,
pairing, signed tickets, command injection, pinned checksums, accessibility trees.

**Experience.** Section 4.4 of the design applies the UX principle: simple surface with the detail one click away, progress from real outcomes only, accessible canvas with a text alternative, learner and pro modes over the same data.

**Testing (planned).** Fake ADB in CI, protocol drift check, real Chromium streaming test in CI,
security tests for hostile origins and replayed tickets, manual verification on a real PC.

**Common failures to expect.** Virtualization off in the BIOS; WHPX not enabled; a stale scrcpy
server version; a viewer that joins mid-stream and waits for a key frame; a loopback server bound
to 0.0.0.0; trusting `Host` or `Origin` without checking both.

## M10d: HUD mode

**What.** A holographic look for mission control: glassy panels with corner brackets and scan
lines, a board that tilts towards your mouse, QA charts generated from your test cases that
lead with the most urgent finding, and a radial launcher for quick actions. A toggle turns it off.

**Why.** Parth wanted the interface to feel like a sci-fi heads-up display. It is our own style,
limited to the dashboard so working screens stay plain and fast (ADR 0014).

**How.**
- `hud/hudMode.ts`: the on/off setting in `localStorage` exposed through `useSyncExternalStore`
  (so every component sees changes at once); `isLiteDevice()`; `tiltFor()` maps the pointer to
  ±3° of rotation.
- The dashboard sets `--rx`/`--ry` on `.dash-stage` with `style.setProperty`; CSS applies
  `perspective`, `rotateX/Y` and `preserve-3d`, so hovered panels can lift with `translateZ`.
- `insights.ts` generates charts from data: each generator (risk matrix, suite coverage,
  readiness, design quality, priority mix) returns rows, series, values, a written finding and a
  severity; `generateInsights` sorts by severity so the dashboard leads with what needs
  attention. `Bars3D` renders any spec. (A decorative globe was tried first; Parth wanted
  charts that mean something in QA, so it was replaced.)
- `achievements.ts`: badges as pure rules over workspace numbers; `useAchievements` celebrates
  newly earned ones once and remembers the seen set. Recorded with the UX principles in ADR 0016.
- `RadialMenu.tsx` places items with `cos`/`sin` of angles from 90° to 180°, passed to CSS as
  variables.

**Concepts.** CSS 3D transforms (`perspective`, `transform-style`), the Fibonacci sphere,
external stores in React, ARIA menu button pattern and focus management, progressive
enhancement and graceful degradation (lite mode).

**Testing.** Unit tests for tilt maths and for every insight generator (counts, written
findings, ranking changes when the data changes). Component tests open the radial menu, check names and focus, close with Escape, run an
action, and check that the toggle is remembered. Playwright opens the radial menu at every
viewport and checks each item is on screen and big enough to tap.

**Common failures.** `+(-0).toFixed(2)` is `-0`, which `toEqual(0)` rejects; labels around a
radial menu overlap (solved with one readout instead); an element whose transform changes size
breaks touch-target measurements.

**Exercises.**
1. Add a generator: cases per suite that were never marked ready ("stale suites").
2. Add keyboard arrow navigation between radial items.
3. Measure frame time for one second and enter lite mode when it is above 20 ms.

**Interview questions.**
- How do you add delight without hurting accessibility or performance?
- What is the difference between graceful degradation and progressive enhancement?
- Why derive insights with rules before reaching for a model, and how do you rank them?

## M13: Agent runtime with approvals and audit

**What.** FORGE can carry out a task for you, such as "create boundary test cases for Quantity
between 1 and 10 in Checkout". It plans the steps, runs the safe ones, shows you exactly what
it will save, and waits for you to approve. Every step is in an audit trail.

**Why.** PRD criterion 6, and the rule that nothing changes your data without a human decision
(ADR 0018).

**How.** `forge_core/runtime/planner.py` turns a task into steps using a product's method.
`service.py` runs them, stops before a writing tool, stores an approval request with a preview,
and continues on approve. TESTFORGE adds tools (`tf.find_project`, `tf.boundary_cases`,
`tf.create_draft_cases`) and methods in `testforge/agent/`. The assistant starts runs through a
`StartRun` effect.

**Concepts.** Hierarchical task networks (tasks, methods, primitive actions); human-in-the-loop
control; least privilege (tools get scoped services, never a session); idempotency and double
submits (row locks, 409); transactional outbox thinking (the write and its audit commit
together); append-only audit logs; state machines for run and step status.

**Testing.** Integration tests prove nothing is written before approval, the write happens
exactly once, rejection skips it, failures are explained, and only the requester or an owner
can decide. The isolation matrix proves another workspace cannot see or approve a run.
Playwright approves a run in the browser and then finds the new draft cases.

**Common failures.** Approving twice (the second must not write again); committing inside a
tool (half-recorded steps); trusting the plan's arguments after generation (preview the
resolved values instead); a filter that invalidates a parent query key and refetches stale
mocks in tests.

**Exercises.**
1. Start a run with an unknown project and read its audit trail.
2. Add a tool `tf.count_cases` and a method that reports counts without approval.
3. Write a test where two approvals race (two clients) and check only one write happens.
4. Draw the run state machine and mark which transitions need a person.

**Interview questions.**
- How do you let automation act safely on production data?
- What belongs in an audit log, and why should it be append-only?
- How do you make an "approve" button safe against double clicks?
- When would you move work from the request to a background queue?

## M13b: QA activity tracking and server-side XP

**What.** FORGE now keeps a timeline of your QA work: projects, test cases, cases made ready,
agent runs and approvals. Each earns XP. You can log extra time (exploratory testing, review,
learning), see a 7-day summary, keep a streak and collect achievements on the Activity page.

**Why.** Parth asked for activity tracking, and the UX principle asks for XP, levels and streaks
that are honest. Counting on the server makes XP the same on every device and impossible to
fake from the browser (ADR 0019).

**How.** `forge_core/activity` stores events and time entries and does the level and streak
maths. `testforge/progress.py` decides what earns XP and computes achievements. The services
that create projects and cases call `record(...)` before they commit, so work and its event
are saved together. `forge_app/activity.py` serves `/activity`, `/activity/summary`,
`/time-entries` and `/progress`.

**Concepts.** Idempotency keys (`dedupe_key` + unique constraint + `ON CONFLICT DO NOTHING`);
writing an event in the same transaction as the change (no lost or phantom events); time zones
(a "day" depends on where the person is: `timezone(tz, occurred_at)` in Postgres, IANA names
validated with `zoneinfo`); gamification design that rewards finished work, not volume.

**Testing.** Integration tests flip a case draft → ready → draft → ready and check the ready XP
is paid once; check run and approval XP; check time-entry validation and that only the author
can delete; check that a time entry yesterday keeps the streak. The isolation matrix covers
all seven new routes. Unit tests pin the level, rank, streak and achievement rules.

**Common failures.** Awarding XP on every save (farmable); computing "today" in UTC for a user
in India (streaks break at 05:30); naive datetimes in filters (rejected with 422); committing
the event separately from the work.

**Exercises.**
1. Add an XP rule for "defect created" (M16) and a test that it pays once.
2. Change the summary to group by ISO week and test the week boundary on a Sunday night.
3. Find the query that would get slow at 100,000 cases and design a counter for it.

**Interview questions.**
- How do you make a reward or payment idempotent?
- Why record an event in the same transaction as the change it describes?
- How do you compute "per day" correctly for users in different time zones?
- What makes a productivity metric honest rather than gameable?

## M10e: One source of truth for XP

**What.** Mission control and the Activity page now show the same XP, level, streak and
achievements, all computed by the server from recorded work. The Activity page got the control
center look: a progress panel with "3 of 5" badge progress, a 7-day pulse chart and a colour-coded
timeline.

**Why.** Two calculations of the same number drift apart. The browser estimate counted the
current state of your cases and the streak counted visits; the server counts real actions once
(ADR 0019). Credibility beats convenience.

**How.** `features/activity/useProgress.ts` is the one query for `/progress`, shared by both
pages through the same query key. `achievements.ts` shrank to icons, the "3 of 5" text and the
"seen" check used to celebrate a badge once. The query uses `staleTime: 0` and
`refetchOnMount: 'always'` because any write can change XP.

**Concepts.** Single source of truth; server state versus client state; cache invalidation and
staleness; deleting code as a feature; accessible charts (a decorative chart plus a real table).

**Testing.** A component test mocks `/progress` and checks the dashboard shows exactly those
numbers and remembers celebrated badges. The Playwright activity journey creates a project and
expects XP on the Activity page; it failed at first because the dashboard had cached `/progress`
before the project existed, which is how the refetch rule was found.

**Common failures.** Caching a value that every write changes; keeping an old client formula as a
"fallback" that shows different numbers; charts with no text alternative.

**Exercises.**
1. Invalidate the progress query in the test-case mutations and compare with refetch-on-mount.
2. Add a "best day this week" line under the pulse chart from the summary data.
3. Show a toast with the XP earned after saving a case, read from the next `/progress` response.

**Interview questions.**
- Why should a gamification score be computed on the server?
- When is `staleTime: 0` the right choice, and what does it cost?
- How do you make a chart accessible to screen reader users?

## M13c: Import from spreadsheets, export to Excel, CSV, PDF and Word

**What.** On a project, "Import or export" lets you upload an .xlsx or .csv of test cases, check
which column is which, preview what will be created and confirm. You can also download the
project's cases as Excel, CSV, PDF or Word.

**Why.** Testers already keep cases in spreadsheets, and teams share documents (ADR 0020).

**How.** `testforge/transfer/tables.py` reads files safely, `mapping.py` guesses columns and
builds cases, `export.py` writes the four formats. `transfer_service.py` saves an import in one
transaction. `forge_app/api/transfer.py` handles the multipart upload and the download.

**Concepts.** Untrusted file handling (allow-lists, size limits, zip bombs, macros, XXE with
defusedxml); CSV/formula injection; multipart/form-data; preview-then-commit flows; idempotent,
all-or-nothing imports; `Content-Disposition` downloads; data mapping and normalisation
(P1 → high, "Approved" → ready).

**Testing.** Unit tests build hostile files in memory: a workbook with a VBA project renamed to
.xlsx, a 60 MB zip that is tiny on the wire, a 51-column CSV, a title that is a formula. Exports
are read back and imported again. Integration tests check the preview saves nothing, the
commit creates cases and suites, a bad row blocks everything, and every format downloads.

**Common failures.** Trusting the file extension; reading formulas instead of values; writing a
user's "=HYPERLINK(...)" title into a spreadsheet as a live formula; importing half a file then
failing; matching "Payments" and "payments" as two suites.

**Exercises.**
1. Import a sheet exported from another test tool and adjust `_SYNONYMS` so it maps itself.
2. Add a "Tags" column to the import and export.
3. Embed a Unicode font in the PDF export and test it with a Hindi title.

**Interview questions.**
- What can go wrong when a web app accepts Excel uploads?
- What is CSV injection and how do you prevent it?
- Why preview an import before saving, and how do you keep the commit all-or-nothing?

## M14: Bring your own model key

**What.** On the Models page an owner connects a model: Claude, GPT, Gemini, Groq, OpenRouter,
NVIDIA NIM, a local Ollama, or any OpenAI-compatible server. FORGE still answers with its own
engine first; when it has no answer, the connected model replies, labelled with its name.

**Why.** PRD criterion 5, and Parth's wish for both native intelligence and any provider with
the user's own key (ADR 0021).

**How.** `forge_core/providers/openai_compat.py` and `anthropic.py` turn the provider-neutral
contract into HTTP calls. `secrets.py` encrypts keys with AES-256-GCM. `network.py` decides
which addresses may be called. `service.py` manages connections and logs usage. The
conversation service calls a `model_responder` only on the engine's fallback.
`forge_app/providers.py` serves the API.

**Concepts.** Adapter pattern and protocol-based contracts; authenticated encryption (AES-GCM,
nonces, associated data, key rotation by key id); server-side request forgery; secrets
hygiene (never log or return keys); graceful degradation (native fallback when the model
fails); honest attribution of AI output; testing HTTP clients with a mock transport.

**Testing.** Adapter tests check the exact JSON and headers sent and how each error is mapped.
They also check that a key never appears in an error message. Integration tests prove:
- the key is stored encrypted and never returned;
- members can't manage connections;
- the model is asked only when FORGE has no answer;
- a failing model falls back.

Playwright connects a fake OpenAI-compatible server and sees a labelled answer.

**Common failures.**
- Sending OpenAI's newer models `max_tokens` instead of `max_completion_tokens`.
- Following redirects to an internal address.
- Losing the encryption key.
- Letting a model's text trigger actions.
- Rate limits on sign-ups in long end-to-end suites.

**Exercises.**
1. Add a "Mistral" preset and test it against the fake server.
2. Store a personal key per user that overrides the workspace key.
3. Pin the resolved IP for a request so DNS rebinding can't redirect it.

**Interview questions.**
- How do you store third-party API keys safely in a multi-tenant app?
- What is SSRF, and how does it apply to user-configurable webhooks or endpoints?
- When should an app use its own logic and when a language model, and how do you tell users which one answered?

## M15: Test runs

**What.** From a project, start a test run: FORGE copies every ready case into it. Work through
the cases one at a time, mark each step, write a note, and record Pass, Fail, Blocked or Skip
(keys P, F, B, S). Complete the run when done; reopen it to correct a result.

**Why.** PRD FR-06 (test execution). A run is the record of what was tested on which build, so
it must not change when cases are edited later (ADR 0022).

**How.** `testforge/execution.py` holds the use cases: `create_test_run` snapshots cases into
`tf_test_results`, `record_result` validates step ids and only accepts results on open runs,
`set_run_status` completes or reopens. Counts come from one grouped query.
`forge_app/api/test_runs.py` is the HTTP layer. The frontend lives in
`features/test-runs/TestRunPages.tsx`; each case panel is keyed by result id, so its draft note
starts fresh per case without effects that copy props into state.

**Concepts.** Snapshot versus reference (temporal data); state machines (open and completed,
409 for a forbidden transition); derived metrics and their definitions (why skipped is
excluded from the pass rate); composite foreign keys for tenant safety; `ON DELETE SET NULL`
to keep history; keyboard-first UIs that ignore keys typed into inputs.

**Testing.** Integration tests prove the order of cases, that the snapshot survives an edit and
a delete, the counts and pass rate, step-result validation, the 409 on a completed run, reopen,
and that executing earns no XP. The isolation matrix covers all 8 new routes from both sides.
Vitest drives the execution page, including the keyboard. Playwright runs a whole journey.

**Common failures.**
- Pointing results at live cases, so history changes.
- Counting skipped as passed or failed.
- Keyboard shortcuts that fire while typing a note.
- Path parameter names that collide with another resource (`run_id` is the agent run).

**Exercises.**
1. Add "rerun failed": a new run holding only the failed and blocked results of a previous one.
2. Assign results to testers and show each tester's queue.
3. Export a run to Excel or PDF with its results (M19 reports).

**Interview questions.**
- Why should a test run copy the test case instead of linking to it?
- How would you define pass rate, and what do you do with skipped and blocked tests?
- How do you keep a completed run from being changed, and when should reopening be allowed?

## M16: Defects you can verify

**What.** When a case fails in a test run, press **Report defect**: the steps up to the failed
one, the expected result and your note are filled in. Ask for triage help to get a severity
suggestion with reasons and similar open defects. Attach a PNG screenshot or a log excerpt.
Then move the defect along: accept, start work, mark fixed in a build, verify the fix in a
build, close, or reopen when it comes back.

**Why.** PRD criterion 8 ("record and verify defects") and FR-06. Verification by a tester is
the step that proves a fix (ADR 0023).

**How.** `testforge/defects/lifecycle.py` is a pure state machine. `evidence.py` recognises a
PNG by its bytes and bounds its size. `triage.py` holds the severity rules and word-overlap
duplicates. `testforge/defect_service.py` numbers defects per project under a row lock,
validates links, records activity and stores evidence. `forge_app/api/defects.py` serves the
API, including files with safe headers.

**Concepts.** Finite state machines and returning allowed moves to the client; per-parent
sequence numbers with `SELECT ... FOR UPDATE`; composite foreign keys that encode a business
rule (assignee must be a member) and `ON DELETE SET NULL (column)`; content sniffing versus
trusting file names; serving user files safely (`nosniff`, sandbox CSP, attachment); deferred
columns; explainable rule-based suggestions versus automatic decisions.

**Testing.** Unit tests cover every rule of the state machine, PNG parsing (including a tiny file
claiming a huge canvas), text versus binary logs, filename cleaning, severity rules and
duplicate ranking. Integration tests walk the life cycle with a reopen, check permissions,
links across projects, evidence headers and triage. The isolation matrix covers 10 new routes.

**Common failures.**
- Letting clients set status directly, skipping verification.
- Two reports at once getting the same number.
- Trusting `image/png` from the browser.
- Serving uploaded text inline, where a browser might run it as HTML.
- Auto-applying a suggested severity.

**Exercises.**
1. Add a comment thread to defects.
2. Show reopen rate and average time to verify per project (M19 reports).
3. Accept JPEG screenshots safely.

**Interview questions.**
- What is the difference between severity and priority? Give an example where they disagree.
- Why should a tester, not the developer, verify a fix?
- How do you store and serve user-uploaded files safely?

## M17: Import Playwright results

**What.** On a project's Test runs page, upload the JSON file from
`npx playwright test --reporter=json`. FORGE stores a completed run with every test per
browser, marks flaky tests, and turns each distinct failure into one draft defect. On
**Review draft defects** you approve, reject or merge each draft; nothing becomes a defect
before that.

**Why.** PRD criterion 9 and FR-07, following the import design doc, simplified now that test
runs and defects exist (ADR 0024).

**How.** `testforge/playwright/report.py` flattens the report (final attempt wins, secrets
redacted, limits enforced). `drafts.py` computes failure signatures, groups failures and
writes draft text from templates. `testforge/playwright_service.py` stores the run, proposes
drafts, and applies review decisions atomically with audit events.
`forge_app/api/playwright.py` serves the upload and the decision.

**Concepts.** Parsing untrusted JSON safely (size, depth and count limits; ignore unknown
fields); idempotency by content hash; normalising volatile text to build a stable signature;
grouping as deterministic "native intelligence"; property-based testing with Hypothesis;
human-in-the-loop approval with all-or-nothing transactions and row locks; audit trails.

**Testing.** Unit tests run on a real report from a small sample Playwright project (in
`backend/tests/fixtures/playwright/`). They also cover bad files, redaction, signature
stability and draft text, plus a property test that normalising twice changes nothing.
Integration tests prove the run and results, idempotency, no re-drafting, merge suggestions,
atomic decisions, the 409 on a repeat decision, and the rate limit. Playwright imports the
same report through the UI.

**Common failures.**
- Taking the first attempt instead of the final one, so flaky tests count as failures.
- Treating `test.fail()` as a failure.
- One draft per test instead of per failure.
- Signatures that include durations or ids, so nothing groups.
- Storing the raw report with its tokens.

**Exercises.**
1. Link imported results to manual cases with the same title.
2. Add a CI endpoint with a project token that wraps the same import service.
3. Group near-identical messages with trigram similarity.

**Interview questions.**
- How do you tell a flaky test from a real failure in a Playwright report?
- How would you deduplicate hundreds of failures into a handful of bugs?
- Why make import idempotent, and how?

## M18: Learning Lab

**What.** A Learning Lab page lists six practical missions with your skill levels. A mission
gives a scenario, a task and hints, and links to a knowledge-base article. You answer in a
structured form (values, partitions, a bug report, ratings, a decision table or multiple
choice). The result lists each criterion with points and feedback. A first pass at 70% or more
earns 25 XP.

**Why.** FR-08. The first user is a fresher, so practice with instant, specific feedback is
worth more than reading alone (ADR 0025).

**How.** `testforge/learning/missions.py` defines missions and their graders.
`grading.py` holds the criterion and score helpers. `testforge/learning_service.py` stores
attempts, awards XP through the activity log with a dedupe key, and computes skill levels.
`forge_app/api/learning.py` serves four routes. The frontend maps each mission's `form` name to
a component (`formRegistry.ts`).

**Concepts.** Rubrics as code; partial credit; structured input over free text so grading is
reliable; idempotent rewards with dedupe keys; evidence-based skill levels; accessible live
results (`role="status"` with a clear accessible name).

**Testing.** Each mission has a model answer in the unit tests that must pass with 100, plus
wrong answers that must fail with the right feedback, and malformed answers that must be
refused. Integration tests check XP is awarded once and progress counts. Playwright fails a
mission, reads the feedback, passes it and sees the XP and the skill count change.

**Common failures.**
- Grading free text with keywords: easy to game and unfair to good answers.
- Awarding XP on every pass instead of the first.
- Feedback that says "wrong" without saying what to fix.
- Giving an element both `aria-labelledby` and `aria-label`: the first wins, so the name you
  expect never appears.

**Exercises.**
1. Add a state-transition mission for the defect life cycle.
2. Suggest the next mission based on the weakest skill.
3. Move missions to YAML files with a JSON schema and keep the same tests.

**Interview questions.**
- How would you test a grading function you wrote?
- What makes a bug report actionable?
- Explain the difference between severity and priority with an example.

## M19: Reports

**What.** Each project has a Report page with findings, headline numbers, the run trend, the
latest result per case, defect flow per week, and flaky tests. You can download it as Excel,
PDF or Word. Project cards show active and critical defects and the last pass rate.

**Why.** FR-06 asks for reports and analytics. A fresher needs to answer "are we ready to
release?" with evidence, not a feeling (ADR 0026).

**How.** `testforge/report_service.py` runs a few grouped queries (including Postgres
`DISTINCT ON` for "latest result per case") and passes plain rows to pure functions in
`testforge/reports/metrics.py`. `reports/export.py` turns the report into sections and renders
them in three formats. `forge_app/api/reports.py` serves the report, the export and the
workspace overview.

**Concepts.** QA metrics and their traps: pass rate excludes skipped tests, readiness, defect
leakage, reopen rate, median rather than mean for skewed durations, flaky tests. Time-zone
correct weekly buckets. Rules that state their evidence. Separating data loading from
calculation so the maths can be unit-tested.

**Testing.** Unit tests use numbers worked out by hand, including a defect created late on
Sunday in UTC that falls on Monday in India. An integration test builds real data (a
Playwright import, two manual runs, a defect) and checks every figure. Exports are opened
and read back.

**Common failures.**
- Counting skipped tests as failures, or as passes.
- Including draft or rejected defects in "open".
- Bucketing weeks in UTC, so a user's Monday work lands in last week.
- Mean time to close dominated by one old defect.
- A "trend" built from runs that were still in progress.

**Exercises.**
1. Add defect leakage: defects found after a run was completed for the same build.
2. Add an SVG line chart for the pass rate with a table alternative.
3. Cache the report for 60 seconds and invalidate it when a result is recorded.

**Interview questions.**
- Which metrics would you show to decide whether to release?
- Why can a high pass rate still hide risk?
- How would you spot flaky tests, and what would you do about them?

## M20: Security pass

**What.**
- A role matrix test.
- An SSRF fix.
- Per-user limits on costly endpoints.
- The schema version table is locked to the migration role.
- Dependency audits in CI.

**Why.** Before packaging (M21), check what an attacker or a runaway script could do. Pin
the answers with tests (ADR 0027).

**How.**
- `tests/integration/test_roles.py` reuses the isolation matrix with a Member's session.
- `forge_core/providers/network.py` now asks "is this address globally routable?".
- `forge_app/limits.py` holds three named limiters.
- `migrations/env.py` revokes write access on `alembic_version` after each run.
- CI runs `pip-audit` and `pnpm audit`.

**Concepts.**
- Authorization vs isolation: wrong workspace gives 404, wrong role gives 403.
- Testing permissions in both directions.
- SSRF: metadata endpoints, private ranges, and why an allow-list of "global" beats a
  deny-list of "private".
- Least privilege for database roles.
- Supply-chain hygiene and transitive dependencies.

**Testing.**
- Every workspace route is called as a Member and must give exactly the expected 403s.
- Address edge cases are unit-tested.
- Limits are hit until a 429 comes back.
- The runtime role's privileges are queried with `has_table_privilege`.

**Common failures.**
- Checking only that forbidden things fail, and missing over-restriction that breaks members.
- Trusting `is_private`: 100.64.0.0/10 and documentation ranges are neither private nor
  global.
- Following redirects in a server-side HTTP client, so the guard is bypassed. This client
  doesn't follow them.
- Rate limiting only login and forgetting the endpoints that cost money.

**Exercises.**
1. Pin the resolved IP in an httpx transport to close the DNS rebinding window.
2. Move the limiters to Postgres so two instances share them.
3. Add a test that every 403 and 429 response body uses the standard error shape.

**Interview questions.**
- How would you test authorization for 60 endpoints without writing 60 tests?
- What is SSRF, and how would you defend a feature that calls user-supplied URLs?
- Why shouldn't the application's database user own its tables?

## M21: Production packaging

**What.**
- Docker images for the API and the web app.
- A production compose file with a migration job.
- A smoke test in CI.
- A deployment guide with backups and a hosting comparison.

Nothing is hosted.

**Why.** "It works on my machine" isn't a deployment. The same containers that CI tests
should run on the server (ADR 0028).

**How.**
- `backend/Dockerfile` builds a virtualenv from `uv.lock` in a build stage and copies it into
  a slim, non-root runtime image.
- `frontend/Dockerfile` builds the PWA and serves it with Caddy (`frontend/Caddyfile`).
- `compose.prod.yml` wires `db` → `migrate` → `api` → `web`.
- `scripts/smoke-prod.sh` checks the running stack from outside.

**Concepts.**
- Multi-stage builds and layer caching (dependencies before code).
- Non-root containers.
- Health checks and `depends_on` conditions.
- Migrations as a one-off job.
- A reverse proxy on the same origin (cookies and CSP).
- Automatic TLS.
- Trusting `X-Forwarded-For` only from your own proxy.
- Backups you have actually restored.

**Testing.** The smoke test runs against a stack started from an empty database. It found
that the image started uvicorn with `module:app` while the app is a factory
(`create_app --factory`). Unit tests would never have caught that.

**Common failures.**
- Baking secrets or a proxy CA into an image.
- Running migrations from every API replica at start-up.
- Publishing the database port.
- Trusting `X-Forwarded-For` from anyone, so login limits are useless.
- Caching `sw.js`, so users are stuck on an old version.
- Never testing a restore.

**Exercises.**
1. Add a backup container that runs `pg_dump` nightly to a mounted folder.
2. Add a staging override file with a different `SITE_ADDRESS`.
3. Run the Playwright journey against the production stack instead of `vite preview`.

**Interview questions.**
- Why run migrations as a separate job instead of in the API's start-up?
- What does a reverse proxy add, and what new risk does it bring?
- How would you roll back a bad release that included a migration?

## M22: Final review

**What.** The acceptance criteria were checked against evidence. The completion report and
demo guide were written, and the demo path was walked through on the production stack.

**Why.** "Done" means each PRD criterion has a test or a run that proves it. It doesn't mean
the code exists.

**How.** `tests/integration/test_native_engine.py` replaces httpx's network transport with
one that fails. The assistant and the agent still have to work, and the test records any
attempt to connect. The demo used Playwright against `compose.prod.yml` on plain http.

**Concepts.**
- Acceptance tests vs unit tests.
- Proving a negative ("no external API") by removing the capability and checking that
  nothing breaks.
- Traceability from requirement to evidence.

**Testing.** The engine test above. The browser walk-through of the demo also found a
missing empty state.

**Exercises.**
1. Run the demo guide yourself and time each step.
2. Write the release notes a QA lead would read.
3. Pick one technical-debt item and write its fix plan.

**Interview questions.**
- How do you show a requirement is met, not just implemented?
- How would you test that a feature works offline or without a third-party service?

## M23: Flaky test detection

**What.** Every project has a Flaky test radar. It scores each test's recent history from
manual runs and imported Playwright reports, says whether the test is flaky, suspect, failing
or stable, shows the evidence (an outcome strip, reasons, three signals), suggests likely
causes and recommends a next step. Test cases get a badge, project cards a count, and the
project report uses the same detector.

**Why.** A flaky test passes and fails without any code change. Teams start ignoring red builds,
and real bugs slip through. Before M23 FORGE only counted Playwright's own retry flag, which
misses manual and single-attempt flakiness and cannot tell flaky from broken (ADR 0029).

**How.** `testforge/flakiness_service.py` loads passed and failed results of the last 60 runs in
one query and builds `Execution` rows. `testforge/flakiness/detection.py` is pure: it groups
executions by test identity, keeps the last 30, computes the retry, same-build and flip signals,
combines them with a noisy-OR, applies thresholds, and writes reasons, hints and a
recommendation. `forge_app/api/flakiness.py` serves it; `FlakyPage.tsx` shows it.

**Concepts.**
- Flaky versus failing versus regression: flakiness is *inconsistency* under the same
  conditions, not a high failure rate. PPPPFFFF is a regression; PFPFPF is flaky.
- Holding conditions constant: a retry in the same job and two runs of the same build are the
  strongest evidence, because the code did not change.
- Noisy-OR: combining independent pieces of evidence as 1 − Π(1 − sᵢ). Any strong signal is
  enough and the total stays below 1.
- Confidence from sample size, and a decision policy that refuses drastic actions on little
  evidence.
- Test identity across runs: test case ids for manual tests, the tool's stable test id per
  browser for automation.

**Testing.** Unit tests build histories as strings ("PFPF", "PR" for a pass on retry) and check
scores worked out by hand: a regression scores 0 and is failing, a fix is stable, one retry in
two runs scores 50, a same-build conflict plus one extra flip scores 75, only the last 30 runs
count, quarantine needs medium confidence. An integration test imports the real Playwright
report, records four manual runs and checks counts, ordering, evidence and the 404 across
workspaces. The Playwright journey opens the radar after an import, and the radar page is
checked at five screen sizes.

**Common failures.**
- Calling a regression flaky because its overall pass rate is 50%.
- Treating blocked or skipped results as failures.
- Merging the same test's histories across browsers, so chromium passing and webkit failing in
  one run looks like a flip.
- Quarantining after one bad run, or quarantining forever with no owner.
- Ordering by run creation time when results were executed at different times.

**Exercises.**
1. Add a time-of-day signal: failures clustered in nightly runs suggest environment load.
2. Add a quarantine flag with an owner and an expiry date, and leave quarantined tests out of
   the pass rate with a visible note.
3. Link imported results to manual test cases by title and show one combined history.
4. Weight recent executions more than old ones and explain the change in the ADR.

**Interview questions.**
- How do you tell a flaky test from a real regression?
- Why are retries dangerous as a fix for flakiness?
- What evidence would make you quarantine a test, and how do you make sure it comes back?
- How would you find the root cause of a test that only fails on one browser?

## M24: Sign in with Google and local mode

**What.** A "Continue with Google" button on the login page, an Account page to connect Google
to an existing account, a switch to turn passwords off, and a local mode that skips the login
page for one person on their own computer (ADR 0030).

**Why.** Parth wanted to sign in with his Google account instead of a password, and no login at
all while he tries FORGE on his PC. Federated sign-in removes password reuse and resets for
users; local mode removes friction for a single-user evaluation without removing authentication
from the product.

**How.** `platform/auth/google.py` is a small OpenID Connect client: it builds the
authorization URL, exchanges the code (with the client secret and PKCE verifier) and verifies the
ID token with PyJWT against Google's keys. `service.py` stores the pending sign-in
(`app_oauth_states`), consumes it once, and signs in, creates or links a user through
`app_user_identities`. `router.py` has `/auth/google/start`, `/auth/google/callback`,
`/auth/methods` and `/auth/local`. The frontend only links to `/start`; the backend's redirects
do the rest, and the result is the same session cookie as a password login.

**Concepts.**
- OAuth 2.0 is about *authorization* (access tokens); OpenID Connect adds *authentication*: an
  ID token, a signed JWT that says who the user is, for whom (`aud`), from whom (`iss`), until
  when (`exp`).
- Authorization code flow: the browser carries only a short-lived code; tokens travel
  server-to-server. PKCE (a secret verifier and its SHA-256 challenge) makes a stolen code
  useless to anyone who did not start the flow.
- `state` against CSRF, bound to the browser by a cookie; `nonce` ties the ID token to this
  sign-in so an old token cannot be replayed.
- JWT pitfalls: never trust the token's `alg` (`none`, RS256/HS256 confusion); always check
  audience, otherwise a token issued to another app logs in to yours.
- Identity is the provider's `sub`, not the email. Linking by unverified email enables
  pre-account takeover.
- Open redirects: only same-site paths after sign-in.

**Testing.** A fake Google (`tests/fake_google.py`) serves the token and key endpoints through
`httpx.MockTransport` and signs real RS256 tokens with its own key, so the production
verification code runs. Unit tests break each claim in turn, forge tokens (wrong key, `alg:
none`, HS256 with the public key, edited payload), rotate keys and check the RFC 7636 test
vector. Integration tests drive the real app and database through start and callback: new
account, returning user after an email change, a callback from another browser (login CSRF),
replay, expiry, cancel, unverified email, an existing password account, linking rules, local
mode guards. Vitest checks the button, Account page and local entry.

**Common failures.**
- `redirect_uri_mismatch`: the URI registered at Google differs from `PUBLIC_BASE_URL` +
  callback path (http vs https, port).
- Building the redirect URI from the Host header: an attacker can make Google send codes to
  their host.
- Merging accounts by email, or accepting `email_verified: "true"` (a string) as verified.
- Using a `fetch()` for the start step: the browser must navigate so Google's page shows.
- A SameSite=Strict state cookie: it is not sent on the redirect back from Google, so every
  sign-in fails.
- Leaving local mode on with the port open to the network.

**Exercises.**
1. Add "Disconnect Google", refusing it when it would leave the account with no sign-in method.
2. Let a Google-only user set a password, with re-authentication through Google first.
3. Add a second provider (Microsoft Entra ID) behind the same identity table and compare what
   changes.
4. Write a test that proves no token or email reaches the logs during a failed sign-in.

**Interview questions.**
- What is the difference between OAuth 2.0 and OpenID Connect?
- Why does PKCE matter even for a server with a client secret?
- What do `state` and `nonce` each protect against?
- Which ID token claims must you check, and what goes wrong if you skip `aud`?
- Why should you not link a social login to an existing account by email alone?

## M25: Quick start from a file

**What.** A Quick start panel on Mission control and Projects: drop a file (or press "Browse
files"), choose a new or existing project, and land on the import preview with the file already
loaded (ADR 0031).

**Why.** Parth wanted to start work straight from a file he already has. Before, it took five
steps across three pages. The quick start removes the navigation, not the safety: the preview
and mapping still come before anything is saved.

**How.** `features/quickstart/fileKind.ts` classifies a file by extension and size (pure,
unit-tested). `QuickStart.tsx` handles the drop zone (`dragenter`/`dragover` must call
`preventDefault()` or the browser refuses the drop), a hidden `<input type="file">` opened by a
real button, and a window-level drop guard while it waits. On "Create project and preview the
import" it creates the project if asked, puts the `File` in a tiny in-memory hand-off
(`handoff.ts`), and navigates. The import pages read it with a lazy `useState` initialiser
(`peekHandoff`, safe to call twice under React StrictMode) and clear it in an effect.

**Concepts.** HTML5 drag and drop and `DataTransfer.types` (check for `'Files'`); why a web
page cannot search the disk and the OS file picker can; client checks for speed vs server checks
for trust; passing non-serialisable data between routes; React StrictMode double-invocation and
why a destructive read in render or an initialiser is a bug.

**Testing.** Unit tests for the file rules and the hand-off. Vitest drives the real route
table: a synthetic drop with a `dataTransfer`, `user.upload` on the picker, asserting that no
POST happens before the button and that the preview request runs after navigation. The
Playwright journey builds a real `DataTransfer` in the page, dispatches `dragover` and `drop`
on the zone, and imports through the real backend.

**Common failures.**
- Forgetting `preventDefault()` on `dragover`: `drop` never fires and the browser opens the file.
- `dragleave` fires when the pointer moves over a child element, so the highlight flickers.
- Relying on MIME type: Windows often reports CSV as `application/vnd.ms-excel` or nothing.
- Reading the hand-off destructively in a `useState` initialiser: StrictMode calls it twice and
  the second call finds nothing.
- A drop zone that is only a `div`: keyboard and screen reader users need a real button.

**Exercises.**
1. Accept several files at once and import each spreadsheet into the same project.
2. Sniff the first bytes (`PK` for xlsx, `{` for JSON) and warn when the extension lies.
3. Add a "Quick start" command to the Ctrl+K palette that opens the file picker.
4. Keep the handed-over file across a reload with IndexedDB, and decide when to delete it.

**Interview questions.**
- Why must client-side file validation always be repeated on the server?
- How would you make a drag-and-drop interface accessible?
- What are the trade-offs of passing a File through router state, a global store, or IndexedDB?
- Why does React StrictMode run some functions twice, and what bugs does that expose?

---

## M24 fix: legacy time zone names

**What.** The progress, activity, report and export endpoints take the browser's IANA time zone.
Chrome on Windows in India sends `Asia/Calcutta`, a legacy name. Both slim Debian 13 images
(the API's Python and Postgres 18) dropped legacy names into a separate `tzdata-legacy` package,
so Python raised `ZoneInfoNotFoundError` (422), and once Python knew the name, Postgres failed
in SQL (500).

**Why this fix.** Installing `tzdata-legacy` in both images would work, but it ties
correctness to image packaging that changes silently. Instead `zone()` validates the name and
returns the zone under its current name, using the IANA link lines (`L Asia/Kolkata
Asia/Calcutta`) in the `tzdata` Python package's `tzdata.zi`. Both Python and Postgres know
every current name.

**How.** `zoneinfo` looks in the system database first, then in the `tzdata` package. The link
table is parsed once and cached. Unknown names still return a clear 422.

**Concepts.** IANA zones and links; why a zone name, not a UTC offset, is needed for daylight
saving; system vs packaged time zone data; the difference between "works on my machine" (full
tzdata) and a slim image.

**Testing.** Unit tests switch off the system database with `zoneinfo.reset_tzpath(to=[])`, so
they fail without the packaged data, whatever the CI machine has installed. `smoke-prod.sh`
calls `/progress?tz=Asia/Calcutta` against the real images, which caught the Postgres half of
the bug that the unit tests could not.

**Common failures.** Testing on a laptop with full tzdata; fixing only the Python side; passing
an unvalidated zone name into SQL; comparing zone names as strings after normalising.

**Exercises.**
1. Find which other legacy names browsers commonly send (`Europe/Kiev`, `US/Pacific`) and add
   them to the smoke test.
2. Store the user's zone on their profile in its current name and compare behaviour.

**Interview questions.**
- Why might a time zone work in development but fail in a container?
- Why not store a UTC offset instead of a zone name?
- How would you test code that depends on data installed on the host?

---

## M26: Runs in a background worker

**What.** Agent runs no longer execute inside the HTTP request. Starting or approving a run
stores it as `queued`; a worker claims it from Postgres, runs one step per transaction, and the
page follows it live. Runs can be paused, resumed, cancelled and retried (ADR 0032).

**Why.** The product direction (P1, approved 7 Dec 2026) needs missions that survive a page
reload, can be stopped, and show what FORGE is doing. A request-bound run dies with the request,
cannot be paused, and blocks the user until it ends.

**How.** `forge_core/runtime/worker.py` calls `core_claim_agent_runs(lease, batch)`, a
`SECURITY DEFINER` SQL function that flips queued runs (or runs with an expired lease) to
`running` using `FOR UPDATE SKIP LOCKED` and returns only ids. For each id the worker opens a
session scoped to the run's workspace (RLS as usual) and calls `service.execute_run`, which
loops `_execute_next`: lock the run row, honour a `control` request (pause or cancel), find the
next step, request approval if it writes and has none, run the tool inside `begin_nested()`
(a savepoint), record the result, commit. The API wakes the worker with an `asyncio.Event` after
queueing so there is no polling delay. `GET /runs/{id}/events` streams the audit log as
Server-Sent Events; the React page refetches the run on each event.

**Concepts.** A database as a job queue; `SELECT ... FOR UPDATE SKIP LOCKED`; leases and
at-least-once execution; why each step must be idempotent or atomic; savepoints; `SECURITY
DEFINER` functions and row-level security; cooperative cancellation (ask, then stop at a safe
point); Server-Sent Events vs WebSockets vs polling; `Last-Event-ID` resume.

**Testing.** Integration tests turn the background task off and call `drain_runs` so each step
is deterministic. States only a live worker produces (claimed, between steps, crashed) are set
directly in the database, then the worker is drained: a dead worker's run is reclaimed, a live
lease is left alone, a run that keeps crashing is given up, a tool that writes then fails leaves
nothing behind. The SSE endpoint is read as a finished stream because it ends once the run
stops being live. Vitest stubs `EventSource` with a fake the test drives. Playwright runs the
whole journey against uvicorn with the real worker.

**Common failures.**
- Claiming without `SKIP LOCKED`: two workers block on, or both take, the same run.
- No lease: a worker that dies holds its run forever.
- Committing a failed tool's partial writes because the failure path commits the transaction.
- Passing "this step is approved" as a function argument: lost when another process continues.
- Using ORM objects after `rollback()` or session close: they are expired (`DetachedInstanceError`).
- An `EventSource` that is never closed reconnects every few seconds forever.

**Exercises.**
1. Replace the half-second poll in the event stream with `LISTEN/NOTIFY`.
2. Add a separate `forge-worker` process entry point and run two of them against one database.
3. Make the lease renew on a timer during a long step instead of only at step boundaries.
4. Add exponential back-off between attempts of a run that crashed its worker.

**Interview questions.**
- How does `FOR UPDATE SKIP LOCKED` make a table safe to use as a queue?
- What does "at-least-once" mean, and how do you make a step safe to run twice?
- Why should cancellation be cooperative rather than killing the task?
- When would you choose Server-Sent Events over WebSockets?
- What are the security risks of a `SECURITY DEFINER` function and how do you limit them?

## M27: Autonomy levels and tool effects

**What.** Each tool says what kind of change it makes (`effect`), each run says how much FORGE
may do without asking (`autonomy`), and a small pure function decides, for every step, whether
it waits for a person. Owners cap the level per workspace.

**Why.** The brief asks for Assist, Supervised and Autonomous modes, and insists they are
enforced by the application, not by a prompt. A model can be talked out of an instruction; it
cannot be talked out of an `if` in the worker that it never sees.

**How.** `policy.needs_approval(effect, autonomy)` is a table (ADR 0033). The worker calls it
before each step. Under Supervised it groups later reversible writes whose arguments are known
into one approval request (`details.steps`), so one click covers the plan's drafts but the
preview still lists each. Under Autonomous a write runs and a `step.auto_approved` audit event
records who allowed it (the run's level). `write_final` always asks. The cap lives on
`app_workspaces`, because the workspace is the host's concept: FORGE CORE only receives the
cap as an argument and refuses a run above it.

**Concepts.** Capability classification (effects) versus authorisation policy (levels); least
privilege by default (Supervised, existing runs migrated to Assist); fail closed (unknown
effect is treated as final, unknown level as Assist); policy as data plus a pure function,
which makes a full matrix test cheap; audit as the price of autonomy.

**Testing.** A unit test checks all 12 effect and level pairs, plus the "nothing final runs
unasked" and "only supervised groups" properties. Integration tests run one plan (read, two
drafts, one final step) at each level and count approvals: 3, 2, 1. Others check the cap
(403), bad levels (422), Owner-only changes and the assistant staying within the cap.

**Failure modes.** A tool that writes but declares `read` bypasses approval: review effects
like permissions. A grouped approval approved after a re-plan could cover steps the person did
not see; plans are fixed today, so it cannot happen yet. The M26 claim counter counted normal
approvals as crashes; it now resets when the worker lets go normally or a step succeeds (the
"approve three times" test found it).

**Exercises.** Add a `write_final` tool (close a defect) and see Autonomous still ask. Add a
per-tool override of the cap. Add a time limit checked at step boundaries.

**Interview questions.** Why enforce autonomy in the executor rather than the planner? How do
you show a person exactly what one approval covers? What should happen to in-flight runs when
an Owner lowers the cap? (Here: the level is fixed at start; lowering affects new runs.)

## AL1: ALIE audit and architecture

**What.** An audit of the repository before building ALIE, the Adaptive Locator Intelligence
Engine, and a plan of fifteen milestones ([design](design/alie.md), ADR 0034). No code.

**Why.** Self-healing is easy to demo and hard to make safe. Deciding where the code runs,
what it may depend on and when it must refuse, before writing it, avoids rebuilding later.

**How.** Searched the code and docs for existing locator, Selenium, Appium and healing work
(none), mapped the mission's proposed components onto modules of one library, and checked each
against the repository's rules: one-way dependencies, Postgres-only, secrets from the
environment, no silent changes.

**Concepts.**
- *Where a decision must run*: healing needs the live driver, so it belongs in the test process,
  not the server. Latency and availability decide architecture as much as code style does.
- *Ports and adapters*: the core depends on a protocol (`AutomationAdapter`); Selenium is one
  plug. A contract test suite proves each plug behaves the same.
- *Normalized model*: web, Android, iOS and desktop name the same ideas differently
  (`id`, `resource-id`, `AutomationId`). The core sees one vocabulary; raw data stays available.
- *Precision over recall*: a healed locator that clicks the wrong button hides a real bug. A
  refusal costs one red test; a false heal can cost a missed regression.
- *Match score is not a probability*: a weighted similarity has no calibration until it is
  measured against labelled outcomes.

**Testing.** Documentation only. The plan puts a scenario benchmark in from the first matcher
(AL6) so false positives are measured early.

**Failure modes of the design.** Weights tuned to our own test app (overfitting); adapter
details leaking into the core; AI used to paper over weak deterministic matching.

**Exercises.** For a page you test, list the attributes of one button and mark which ones would
survive a redesign. Write down three changes where healing should refuse.

**Interview questions.** What is a false positive in self-healing, and why is it worse than a
false negative? Why might a self-healing library keep its own SQLite file instead of using the
product's Postgres? How would you prove a confidence threshold is right?

## AL2: ALIE core, normalized element model and adapter contract

**What.** The `alie` package: a normalized description of a UI element that works for web,
Android, iOS and desktop (`ElementSnapshot`), framework-neutral locators, the
`AutomationAdapter` contract every framework plug must implement, an in-memory fake adapter,
and a contract test suite. No healing yet: this is the floor the healing engine stands on.

**Why.** If the matching code ever touches a Selenium `WebElement`, adding Appium later means
rewriting it. Defining the element and the adapter first, and proving the contract with a
second implementation (the fake), keeps every later milestone framework-free.

**How.**
- `ElementSnapshot` names concepts every platform has (`kind`, `text`, `accessible_name`,
  `accessibility_id`, `native_id`, `path`, ancestors, neighbours, state). Everything except
  platform, kind, raw tag and state is optional, so Android never fakes a CSS class.
- `kind_from_web/android/ios/uia` turn each platform's type names into one vocabulary, so a
  `<button>` that becomes `<a role="button">` is still a button.
- `Locator` is `strategy=value`; `PLATFORM_STRATEGIES` says which strategies exist where.
- `AutomationAdapter[H]` is a `typing.Protocol` generic over the framework's handle type. Handles
  stay opaque; only snapshots cross into the core.
- `AdapterContract` is a plain test class that adapter tests subclass with two fixtures.

**Concepts.**
- *Ports and adapters (hexagonal architecture)*: the core owns the interface; frameworks plug in.
- *Structural typing*: a `Protocol` needs no inheritance; anything with the right methods fits.
- *Contract tests*: one suite, many implementations. It is how you know a new adapter really
  behaves like the others, not just compiles.
- *Value objects*: frozen dataclasses compared by value; normalization in `__post_init__` means
  two snapshots of the same element compare equal however the driver formatted them.
- *Privacy by construction*: dropping `value` attributes in the model means no later code can
  leak a typed password, however careless it is.
- *Schema versioning*: stored JSON carries `schema: 1`; readers refuse versions they do not know.

**Testing.** 138 ALIE tests: kind mappings per platform; locator parsing and platform rules;
snapshot normalization, privacy and size caps; 12 malformed-data refusals; a Hypothesis
property that any snapshot survives JSON and normalizing twice changes nothing; the fake
adapter's strategies, XPath and CSS subsets, stale handles, navigation hooks and closed sessions;
the contract suite run against the fake in two configurations; a meta-test that the suite fails
an adapter which hides errors; and subprocess checks that importing ALIE loads nothing from
FORGE or any framework. The two new import contracts were shown to fail on a planted import.

**Failure modes.** A lenient fake makes scenarios pass that a browser would fail; the fake
refuses anything outside its documented subset to prevent that. A snapshot that grows without
limits fills the history store; text, attributes and context lists are capped. `inspect` on a
huge page is slow; it takes a `limit` and a `kinds` filter.

**Exercises.** Add `kind_from_flutter` for Flutter semantics roles. Write a `ContractPage` for
an Android screen and run the suite against a fake Android screen. Extend the fake's CSS subset
to descendant combinators and add tests first.

**Interview questions.** Why is "nothing found" an empty list rather than an exception? Why do
the core and the adapters share a `Protocol` instead of a base class? What belongs in a
normalized model and what stays in `attributes`? How do you test that an interface is
implementable by more than one framework before the second framework exists?

## QA1: forge-agent, a live browser QA agent

**What.** A program that runs on the tester's own computer and carries out test scenarios
written in plain language in a real, visible browser, then writes a report with a screenshot of
every step. It can also read a page and draft test cases from what the page declares.

**Why.** Parth wants FORGE to keep testing when no Claude session is available, on any website
or app. A deterministic agent needs no model and no network beyond the site under test, and
every decision it makes can be explained.

**How.**
- `language.py` turns each line into a `Step` with ordered regular expressions; the first match
  wins. A line that matches nothing is refused with its number and the closest known pattern
  (`difflib`).
- `driver.py` defines the `Driver` protocol. `browser.py` implements it with Playwright: one
  browser, one fresh context (a throwaway profile), one page. Listeners collect console errors,
  failed requests and page errors.
- Finding an element is a list of strategies (button by name, link by name, label, text, test
  id, then looser matches). Each strategy is a Playwright locator; only visible matches count.
  One match wins; several fail the step.
- `runner.py` runs steps in order, screenshots after each, stops at the first failure and marks
  the rest skipped. Secrets are read from the environment at the moment of typing.
- `explore.py` runs a small script in the page to list controls with accessible names and
  constraints, then applies test-design rules (equivalence partitions, boundary values,
  required fields) to draft cases.
- `report.py` writes JSON and an HTML page; every value is escaped. Screenshots are separate
  files under `shots/` that the page links to, so share the whole report folder, not only
  `report.html`.

**Concepts.**
- *Browser automation protocols*: Playwright talks to Chromium over the Chrome DevTools
  Protocol and to Firefox and WebKit over patched protocols. `channel="chrome"` drives the
  Chrome already installed instead of a bundled build.
- *Accessible names*: how assistive technology names a control (label, aria-label, text). Tests
  that find elements the way users and screen readers do break less than CSS selectors.
- *Auto-waiting and polling*: pages change after an action; the agent polls for a target or a
  text until a timeout instead of sleeping a fixed time.
- *Refusing ambiguity*: clicking the first of two "Delete" buttons can pass a test while doing
  the wrong thing. A false pass is worse than a clear failure.
- *Protocols (structural typing)*: the runner depends on `Driver`, so a fake driver tests it
  and an Android driver fits later.
- *Secrets hygiene*: indirection (`${env:NAME}`), late resolution and masking at every output.
- *Test-design techniques*: boundary value analysis (n and n+1 for maxlength), equivalence
  partitions (valid and invalid email), required-field negatives.

**Testing.** Unit tests with a fake driver for run rules (stop at failure, skipped steps,
crashes become failed steps, secrets never reach reports); parser tests for every pattern and
refusal; drafting tests on a fixed snapshot; real-browser tests against pages served on
127.0.0.1 (the society-billing demo and a "tricky" page with two identical buttons, late
content, a console error and a 404). CI installs Chromium and refuses to skip those tests.

**Failure scenarios.** A label shared by two fields (refused: use `css=` or `testid=`); text
that appears only after an animation longer than the timeout (raise `--timeout`); a site that
blocks automation or needs a CAPTCHA (cannot be automated honestly; test on a staging build);
a missing `${env:...}` variable (that step fails and says which variable); Chrome not
installed (`--browser chromium` after `playwright install chromium`).

**Exercises.**
1. Write a scenario for a practice site's login page and run it with `--browser chrome`.
2. Make a step ambiguous on purpose and read the error; fix it with `testid=`.
3. Run `forge-agent explore` on a form and compare the drafts with your own boundary cases.
4. Add a `${env:...}` password and confirm it appears nowhere in `report.json`.

**Interview questions.**
- Why prefer role and label locators over CSS or XPath?
- What is the difference between implicit waits, explicit waits and auto-waiting?
- How would you keep test credentials out of reports and logs?
- When should an automated step fail instead of picking the first matching element?
- How would you design one scenario format that runs on web and Android?

## QA2: bringing agent runs into FORGE

**What.** Upload the agent's `report.json`, or a ZIP of run folders made by `forge-agent pack`,
on the Test runs page. FORGE stores a completed run, one result per scenario with the outcome of
every step, and proposes a draft defect for each failed scenario with its screenshot attached.

**Why.** The agent runs on the tester's computer; FORGE is where results are tracked, triaged and
reported. Upload first keeps the security model unchanged (a signed-in person uploads); a
paired agent needs a machine credential, designed with the live view in QA3 (ADR 0036).

**How.**
- `testforge/agentrun/report.py` reads the upload in memory. A ZIP is checked before reading:
  entry count, total unpacked size, then each named file with a size cap (`read(limit + 1)`).
  Only screenshots a step names inside its own folder are read, so `../` tricks find nothing.
- `agentrun/drafts.py` signs a failure from scenario, failing action, and the normalised step
  and error text (numbers, ids and times removed), so tomorrow's identical failure matches.
- `agent_run_service.py` mirrors the Playwright import: dedupe by file hash, store results,
  look up drafts and open defects with the same signatures, create new drafts, attach evidence
  through the same PNG and log checks as manual evidence, write one activity and audit entry.

**Concepts.** Idempotent import (content hash), failure signatures and deduplication, zip bombs
and path traversal, human review before a draft becomes a defect, reuse over a second pipeline.

**Testing.** Real reports from forge-agent in Chrome are the fixtures, paired with tiny generated
PNGs. Integration tests run against Postgres with row-level security and read the stored
screenshot back over HTTP. The UI test drives the radio choice and upload.

**Failure modes.** A plain `report.json` keeps no screenshots (FORGE warns and suggests the ZIP);
a missing screenshot is a warning, not a failure; an image that is not a PNG is not attached; a
step changed in the scenario creates a new signature and so a new draft.

**Exercises.**
1. Import the same ZIP twice and explain the 200 response.
2. Change only the date in a failed report and import it: why is no new draft created?
3. Build a ZIP with a step screenshot named `../../secret.png`. What does the parser do?

**Interview questions.**
- How do you make a file import idempotent, and what are the limits of hashing the file?
- How would you defend a server that accepts ZIP uploads against zip bombs and path traversal?
- Why group failures by a normalised signature instead of the raw error message?

## QA4: the agent on Android

**What.** `forge-agent run login.forge --android` runs a scenario in an Android app on
BlueStacks, an Android Studio emulator or a USB phone. `forge-agent devices` finds the device,
`forge-agent inspect` lists what is on the screen with the line that names each element.

**Why.** Parth tests apps as well as websites. One scenario language and one report format for
both means one import, one set of drafts and one habit to learn.

**How.**
- Appium is a server that turns WebDriver commands into UiAutomator2 calls on the device over
  ADB. `forge_agent/appium.py` is a small client for those commands (JSON over HTTP), written on
  the standard library instead of pulling Selenium in.
- `forge_agent/uia.py` parses the screen hierarchy (the XML UiAutomator2 returns) into nodes
  with bounds, flags and an XPath by position. Finding a target walks strategies in order (text,
  accessibility label, resource id, hint, the label before a field) and stops at the first with
  exactly one visible match. Two matches fail the step.
- `forge_agent/android.py` asks Appium for that one node by its XPath, compares the element's
  rectangle with the node's bounds, and only then taps or types. A label inside a tappable row
  taps the row; `check` taps only when the state differs and reads the state back.

**Concepts.** The W3C WebDriver protocol, Appium drivers and capabilities (`noReset`, `udid`,
`appPackage`), ADB and `adb connect` for emulators, the accessibility tree, stale elements and
time-of-check versus time-of-use, deep links.

**Testing.** No emulator in CI (no KVM), so two fakes: a small app that implements the driver's
session protocol and renders real-shaped hierarchies, and a fake Appium server that speaks the
wire format over HTTP and drives that app. `run --android` is tested end to end through the
CLI, HTTP client, driver, runner and report.

**Failure modes.** Appium not running (a readable "cannot reach Appium" and exit 2); no device
or BlueStacks ADB off (`devices` says how to turn it on); an element that moves while it is
being tapped (read again, never tapped blindly); a secret echoed on screen (screenshot withheld);
`expect url` in an app (refused before the run starts).

**Exercises.**
1. Run `forge-agent inspect` on an app and pick an element marked "not unique". How would you
   make it unique without changing the app? And with changing the app?
2. Why does the driver check the element's rectangle after finding it by XPath?
3. Write a scenario that scrolls a long list to an item and opens it.

**Interview questions.**
- What does Appium add on top of UiAutomator2, and what does `noReset` protect?
- How do you choose a locator strategy for a native Android element, and why are
  accessibility labels better than XPath for both tests and users?
- How would you test an Appium-based tool without an emulator?

## QA5a: results from Java and Python test tools

**What.** FORGE imports JUnit XML, TestNG and Robot Framework results, and `forge-agent suite`
runs a Maven, Gradle, pytest or Robot suite and packs the result files for that import.

**Why.** Most real automation already exists as Selenium/TestNG, JUnit, pytest or Robot suites.
Taking their results in, rather than asking for rewrites, makes FORGE useful on day one for a
team that already tests.

**How.**
- `testforge/xunit/report.py` recognises the format by its root element (`testsuites` or
  `testsuite`, `testng-results`, `robot`) and turns each test into the same `ParsedTest` row the
  Playwright import uses, so storing, grouping, drafts and flaky detection are shared.
- Failures are located from the test's own stack frame (`at com.shop.CheckoutTest.appliesCoupon
  (CheckoutTest.java:6)` or pytest's `tests/test_login.py:18:`), so one broken page that fails
  many tests becomes one draft.
- `forge_agent/suites.py` builds the tool command (wrapper first), records the start time, runs
  it, and keeps only result files modified after the start.

**Concepts.** JUnit XML as the de facto results format; Surefire per-class reports and rerun
elements; TestNG configuration methods and why a failed `@BeforeMethod` skips tests; Robot
keywords and long names; XML external entities (XXE) and billion-laughs attacks, and why we
refuse DTDs; file modification times as a freshness check.

**Testing.** Hand-written fixtures for each format (shapes from the published schemas), plus one
real Surefire report from a real Maven + JUnit 5 run. The API is tested on Postgres. The agent's
`suite` command is tested with a fake runner and with a real pytest run through the CLI.

**Failure modes.** A file that is not a result file (named in a warning when inside a ZIP,
refused alone); a DTD (refused); stale reports from an earlier build (not packed); a build that
does not compile (no result files, exit 2 with a hint); one result file over 20 MB (left out and
named).

**Exercises.**
1. Run `forge-agent suite pytest` on a project with one failing test, import the ZIP, and read
   the draft. What command does it give to rerun the test?
2. Why would importing `system-out` be risky? Find something sensitive in a real Surefire file.
3. Make a TestNG `@BeforeMethod` fail and import the result. Which tests are skipped and why is
   the setup failure kept?

**Interview questions.**
- What is JUnit XML, and why can tools as different as pytest and Maven both produce it?
- What is an XXE attack, and how do you parse untrusted XML safely in Python?
- How would you tell a flaky test from a real failure using only result files?
## Live model list (ADR 0039)

- **What:** picking a provider fills the form; the key unlocks a dropdown of real model ids.
- **Why:** model ids are long and easy to mistype; the provider already publishes them.
- **How:** the browser posts kind + key to `/providers/models`; the server builds the same
  adapter it uses for chats, calls `GET /models` (Anthropic `GET /v1/models?limit=1000`), and
  returns sorted ids. The form debounces (600 ms) so typing a key sends one request, not twenty.
- **Concepts:** backend-for-frontend proxy (keys never touch provider CORS from the browser),
  SSRF guard reuse, debouncing, derived state (name follows the provider until edited, no effect).
- **Testing:** httpx `MockTransport` fakes each provider's response shape; vitest mocks the API.
- **Failure modes:** wrong key (shown, typing still allowed), rate limit (429), local Ollama
  unreachable from a container (`ALLOW_PRIVATE_PROVIDER_URLS`, address `host.docker.internal`).
- **Exercise:** show each model's context window where the provider returns it.
- **Interview question:** why proxy a list call through your server instead of calling the
  provider from the browser? (Key exposure, CORS, SSRF and logging control.)

