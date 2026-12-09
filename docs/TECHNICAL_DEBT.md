# Technical debt

Known shortcuts, each with the reason it is acceptable now and what would trigger paying it.

| Item | Why it exists | Pay it when | Added |
| --- | --- | --- | --- |
| Uvicorn startup logs are plain text, app logs JSON | Minor | Choosing hosting / log shipping (M21) | M2 |
| Rate limiting is in-process and resets on restart | One backend instance | A second instance is deployed | M4 |
| Registration reveals whether an email exists (409) | Usability; rate limited | Before public launch, consider email verification flow | M4 |
| No password reset or email verification yet | Needs an email provider (approval) | M20 or when an email service is approved | M4 |
| Members are added by email only if they already have an account | No email provider yet (needs approval) | Email invitations when a provider is approved | M5 |
| Test transactions share one `now()`, so creation-order assertions compare sets (lists now break ties by title) | Transaction-per-test design | If ordering tests matter, use `clock_timestamp()` defaults | M5 |
| Offset pagination, not keyset | Simple; lists are small | Lists reach thousands of rows | M6 |
| Migrations import the RLS SQL helper from `forge_core.db` | Avoids copy-paste | If the helper must change, copy the old SQL into old migrations first | M6 |
| Test steps in JSONB | Simple editing | Per-step querying or reporting needs a table | Plan |
| Expired sessions are purged only on login | Simple | Add a scheduled cleanup with background jobs | M4 |
| No license file (all rights reserved by default) | Open question for Parth | Before any external sharing | M1 |
| Frontend uses oxlint, not ESLint | Vite template default | A needed rule is missing in oxlint | M1 |
| TypeScript pinned to ~5.9 | openapi-typescript 7.13 breaks on TypeScript 7 | A compatible openapi-typescript release | M7 |
| Deletes confirm with `window.confirm` | Simple | Design pass adds an accessible confirm dialog | M7 |
| No offline editing; the app shell opens offline but data needs the network | Avoids caching private data | Users ask for offline use | M7 |
| Test-case list shows the first 50 only (no paging controls) | Lists are small | A project passes 50 cases | M7 |
| e2e accounts accumulate in the CI database only; local runs add users to the dev DB | Simple, unique emails | Add a reset script if the dev DB gets noisy | M8 |
| `upload-artifact` pinned to v4 (newer major not verified from here) | Could not check releases | Bump when Dependabot is added | M8 |
| Message typed while switching conversation can be lost | Rare | Keep drafts per conversation | M9 |
| Conversation list not paginated (50 newest) | Small numbers | Users exceed 50 conversations | M9 |
| Engine trace stored on every reply | Small; useful for evals | Add retention when traces grow | M9 |
| Eval set (80 sentences) was used while tuning, so it is not fully blind | Small team, early stage | Add fresh held-out sentences before each tuning round; grow to 300+ | M10 |
| Project names matched exactly (case-insensitive); no typo tolerance | Simple and predictable | Users misspell names often: add edit-distance matching | M10 |
| Engine trains at process start | Milliseconds today | Training data grows past a few thousand sentences | M10 |
| No visual regression baseline (pixel diffs) | Geometry checks catch most breakage | When the design stabilises | M10b |
| Dark mode follows the OS but has not been reviewed page by page | Low risk | Design pass | M10b |
| 30 knowledge articles, not the planned ~60 | Quality over count for the first pass | Grow to ~60 alongside the Learning Lab (M18) | M11 |
| Knowledge eval set (40 questions) was written by the same author as the articles, and 4 content gaps were fixed after the first run | Early stage | Collect real questions from use; add them blind before editing articles | M11 |
| Lexical search only: paraphrases without shared words or aliases are missed | No model needed | Optional embeddings when a provider or local model is configured | M11 |
| Runtime DB role can write the global knowledge tables | Startup sync uses the app's connection | A second service shares the database: sync with the owner role instead | M11 |
| "what is the meaning of life" is routed to the knowledge skill (which then says it found nothing) | Honest outcome, one eval miss | Add an out-of-domain check for knowledge questions | M11 |
| Greedy pairwise is near-optimal, not optimal (10 rows for 3^4; best is 9) | Simple, deterministic, explainable | Users need minimal suites: add a post-pass that drops redundant rows | M12 |
| Decision tables list every rule; no automatic merging of "don't care" rules | Merging needs expected outcomes | Add outcomes per rule and merge identical-outcome rules | M12 |
| Technique results are not saved as test cases | Stateless first | M13 runtime: "create these as draft test cases" with approval | M12 |
| Dashboard fetches each project's first page of cases (one request per project, max 50 cases each) | Small workspaces | Add a server-side workspace stats endpoint before workspaces pass ~20 projects | M10c |
| Dark theme only | Matches the control-center brief | Users ask for light, or contrast review finds issues | M10c |
| Screen-share capture path has no automated test (needs a real share prompt) | Fallback path and pure parts are tested | Add a Playwright test with a fake media stream | M10c |
| Bug capture copies a report; nothing is stored | Defects arrive in M16 | M16: turn the capture into a draft defect with an attachment | M10c |
| Device lab streams use the agent's fixed loopback port 47821 (CSP lists it) | A fixed port keeps the CSP strict | Port conflicts are reported; then add a small port range to the CSP | DL0 |
| Lite-mode detection uses hardwareConcurrency and deviceMemory (Chromium only) | Cheap heuristic | Measure frame times instead if users report jank | M10d |
| Plans are fixed at creation; no re-planning (retry from the failed step exists since M26) | Runs are short and deterministic | Runs call slow or flaky external systems | M13 |
| A pause or cancel request waits for the current step's row lock | Steps take milliseconds | Long tools (local agent, model calls): check the request inside the tool or run outside the lock | M26 |
| Each open run event stream polls Postgres every 0.5 s | A few watchers | Many concurrent watchers: `LISTEN/NOTIFY` from the audit insert | M26 |
| `core_claim_agent_runs` is executable by PUBLIC (function default) | Only the owner and runtime roles exist; the function returns ids only | A database shared with other roles: revoke from PUBLIC and grant to the runtime role in `create_app_role.sql` | M26 |
| The worker runs inside each API process | One process today; leases make several safe | Heavy or slow tools: add a separate worker process from the same image | M26 |
| No per-run time or cost limit | Every tool is deterministic and takes milliseconds | Model calls or device-lab tools: add `time_limit` and budget checks at step boundaries | M27 |
| The workspace cap is one level for every tool | Only one write tool exists | Tools with very different risk: per-tool overrides of the cap | M27 |
| Chat can start only boundary-case runs; pairwise needs the Runs API or page | Parameter syntax is awkward in chat | Add a guided multi-turn form for pairwise | M13 |
| Achievement stats load every case row of a workspace to check step completeness | Simple and exact for thousands of cases | Workspaces reach tens of thousands of cases: keep counters or a generated "complete" column | M13b |
| No XP backfill for work done before M13b | Pre-release; few existing workspaces | Real users upgrade with history | M13b |
| Activity events are never pruned | Small rows | Table growth: summarise older days and prune | M13b |
| `/progress` is refetched on every page visit (no cache) | One small query; any write can change XP | Many users or slow summaries: push changes or invalidate on writes | M10e |
| PDF export uses reportlab's built-in fonts (Latin-1 only) | No font files to ship | Users write test cases in non-Latin scripts: embed a Unicode font such as Noto Sans | M13c |
| Import commits by re-uploading the file instead of a stored, signed upload | Nothing to store or expire; 5 MB cap | Files grow, or uploads come from slow connections | M13c |
| Only test cases import and export | Matches the first ask | Defects (M16), runs (M15), activity and reports (M19) | M13c |
| Provider destination is checked before each call, but DNS could change between check and request (rebinding) | Owner-only configuration; link-local always refused | Multi-tenant hosting: pin the resolved IP for the request or use an egress proxy | M14 |
| Model answers are not streamed | Short answers; simpler UI | Long answers feel slow | M14 |
| Keys are per workspace, not per user | One owner configures for the team | Users want their own personal keys | M14 |
| No command to re-encrypt keys after rotating the encryption key | Rotation keeps old keys readable | First real rotation | M14 |
| No cost estimate per call (tokens only) | Prices change often | Users ask what a month costs | M14 |
| Test runs can't assign cases to testers or plan across builds | One tester (Parth) first | Teams split a run between people | M15 |
| Executing tests earns no XP | Agreed XP rules don't cover it; clicks are easy to farm | A fair rule is agreed (for example per completed run) | M15 |
| A run's snapshot copies step JSON per result | Simple and exact history | Runs with thousands of long cases: store snapshots once per case version | M15 |
| Defect evidence is stored in Postgres | Simple, covered by RLS and backups; 5 MB and 10 files per defect | Hosting with many screenshots: move bytes to object storage with signed URLs | M16 |
| Only PNG and text logs are accepted as evidence | Matches the device lab and Playwright import needs | Users want JPEG, video or HAR files | M16 |
| No comments thread on a defect (only the last decision note) | Activity timeline keeps the history of moves | Teams discuss defects in FORGE | M16 |
| Duplicate detection is word overlap on title and actual result | Deterministic and explainable | Many false negatives on rephrased reports: add stemming or the knowledge-base search | M16 |
| Playwright import parses inside the request | 20 MB cap; a few thousand tests take well under a second | Larger suites: background worker with streaming JSON | M17 |
| Duplicate signatures match exactly | Deterministic and explainable | Same bug with different messages: fuzzy matching (trigram) | M17 |
| Imported results aren't linked to manual test cases | Names rarely match exactly | Users want coverage across manual and automated tests | M17 |
| Import rate limit is in-process | One backend process | Several instances: shared limiter | M17 |
| Learning Lab missions are defined in code | Six missions, reviewed like code, tested with model answers | Content authors who aren't developers: move missions to Markdown or YAML with a schema |
| Bug-report grading checks structure, not meaning | Deterministic and explainable (ADR 0025) | Learners game the checks: add an optional, clearly labelled model review that never changes the score |
| Skill level is the best score, with no decay or spaced repetition | Simple and evidence-based | Learners want practice plans: schedule reviews of weak skills |
| Reports are computed on every request | Always current; about six grouped queries per project | Slow pages on large workspaces: nightly summary tables or a short cache |
| No point-in-time or cross-project report | Current state per project covers the MVP | Managers want release sign-off snapshots or portfolio views |
| Report page uses tables and meters, no charts | Accessible and structural; redesign can chart the same API | Users want visual trends |
| Provider DNS answer can change between the guard's check and httpx's connect (rebinding window) | Checked on every use; only Owners set URLs | Untrusted users can set URLs: pin the checked IP in a custom httpx transport | M20 |
| pnpm overrides pin `glob` and `minimatch` for `workbox-build` | Fixes build-time advisories without waiting for upstream | Remove once `vite-plugin-pwa` ships patched versions | M20 |
| Cost limits (model calls, uploads, exports) are in-process | One backend process | Several instances: shared limiter (Redis or Postgres) | M20 |
| One-machine deployment; no high availability | Fits a pilot and the budget (ADR 0028) | Users need uptime guarantees: managed Postgres plus two API instances with shared limiters |
| Backups are a documented cron, not automated in the stack | Depends on where backups go | Hosting is approved: add a backup container or use the provider's snapshots |
| Quarantine is a recommendation only; no quarantine flag that leaves a test out of pass rates | Avoids a schema change and a reporting policy decision in M23 (ADR 0029) | Teams want to quarantine from the UI: add a flag with owner and expiry, and show quarantined tests separately in reports | M23 |
| Flaky detection runs on every radar, report and overview request | One narrow query per project, fine at MVP sizes | Slow overview on many projects: cache per project and invalidate on new results | M23 |
| OpenAPI JSON stays reachable in production (docs UI is hidden) | Harmless schema, useful for clients | Policy requires hiding it |
| No way to disconnect Google or set a password on a Google-only account | Keeps M24 to sign-in and connecting; both need re-authentication rules | Users ask, or before a hosted launch | M24 |
| Google sign-in limiter is in-process, like the login limiters | One backend instance; pending sign-ins are already in Postgres | A second instance is deployed | M24 |
| Local mode trusts the Host header and private client addresses | Defence in depth for a single-user computer, not authentication | Never: local mode must stay off on any reachable install (documented) | M24 |
| Google sign-in not yet exercised against the real Google | Needs Parth's OAuth client (external account step) | Parth creates the client; then run the DEPLOYMENT_GUIDE check | M24 |
| ALIE requires Python 3.13 although Selenium users often run 3.10 to 3.12 | CI tests only 3.13; claiming older versions untested would be dishonest (ADR 0034) | AL15, or the first user on an older Python: add a CI version matrix and lower `requires-python` | AL1 |
| Device lab DL6 plans its own locator derivation | Designed before ALIE existed | DL6 starts after AL2 and AL4: build it on ALIE's element model and fingerprints instead | AL1 |
| Fake adapter evaluates only a subset of XPath and CSS | Enough for scenarios; anything else is refused, never guessed | Scenarios need combinators: extend the subset with tests, or run them through the Selenium adapter | AL2 |
| `alie` is installed through the dev dependency group, not as a dependency of the app | Nothing in FORGE imports it yet | AL-I: `testforge` reads ALIE reports and takes a real dependency | AL2 |
| forge-agent drives one page: no iframes, popups, new tabs, file uploads or downloads | QA1 covers the common form and navigation flows first | A real scenario needs them: add steps (`switch to frame`, `upload`) with tests | QA1 |
| forge-agent locators are not self-healing | ALIE's Playwright adapter is AL12 | AL12: wire ALIE behind the agent's finding strategies, suggest-only first | QA1 |
| Edge, Firefox and WebKit runs not yet exercised (Chromium and Chrome are) | Not installed in this environment | Run the browser tests with `FORGE_AGENT_TEST_BROWSER=firefox` and others in CI or on Parth's PC | QA1 |
| The agent's report keeps screenshots as files beside the HTML | Simple and small; FORGE upload comes in QA2 | Done in QA2 by upload (ADR 0036); automatic upload waits for pairing (QA3) | QA1 |
| The API image installs every workspace package, so it carries the forge-agent and Playwright's Python package (no browsers) | `uv sync --all-packages` keeps the Dockerfile simple | Image size matters, or QA2 adds an agent API: install only `forge-app` and its dependencies | QA1 |
| Request bodies are capped at 21 MB for every route by one middleware | The largest upload is 20 MB; a per-route cap would need routing in the middleware | A route needs a bigger upload: give the middleware per-prefix limits, and set the same cap in Caddy | QA2 |
| Quick start doesn't recognise `.xml` result files | The import form covers them; quick start classifies by extension and `.xml` is ambiguous | Sniff the root element in the browser and hand the file to the Java and Python import | QA5a |
| TestNG `started-at` with a zone name (`IST`) and zone-less times are read as UTC or not at all | Python can't map zone abbreviations reliably | Ask the tester for the zone at import, or read the machine's offset from `forge-agent suite` | QA5a |
| Android runs have not been exercised on a real device in CI | No KVM in the cloud runners, so tests use a fake app and a fake Appium server | Before calling QA4 Verified: one live BlueStacks or emulator run (Parth's PC), then consider an emulator job on a KVM runner | QA4 |
| Android screenshots are withheld, not masked, when a secret is readable on screen; the check reads the hierarchy (before and after capture), so a secret drawn without accessibility text (a canvas, an image) is not seen | Masking needs image editing and exact on-screen bounds; withholding is safe for normal views | A real app often echoes a secret: draw boxes over the node bounds (Pillow or a tiny PNG writer) | QA4 |
| Android: no WebView contexts, multi-touch, long press or explore mode | QA4 covers native screens and common gestures first | A scenario needs them: add steps with tests; explore lands with QA6 | QA4 |
| Agent results reach FORGE only by a person uploading a ZIP | No machine credential yet; pairing is a security design of its own (ADR 0036) | QA3: pair the agent with backend-signed tickets and upload when a run ends | QA2 |
| Passed agent results keep only screenshot paths, not the images | Evidence lives on defects (ADR 0023); storing every step image would grow the database fast | A run page needs them (QA3): store thumbnails or keep them on the PC and stream | QA2 |
| Screenshots blank a secret only where it is text (fields, page text); a copy drawn on a canvas or into an image cannot be found and would be captured | No way to find text in pixels without OCR; a secret typed into a password field (the normal case) never renders | Parth decides (CodeRabbit security thread on PR 43): keep, add a `--no-screenshots-after-secrets` switch, or withhold screenshots after any secret typed into a non-password field | QA1 |
