# FORGE MVP completion report

Date: 5 December 2026 · Milestones M1 to M22 · Repository: private, `main` branch

## Verdict

All 10 MVP acceptance criteria from the PRD (section 5) have passing automated tests. Every
merged milestone had green CI on `main`, and each feature was exercised end to end with
Playwright against the real stack (uvicorn, Postgres and the built PWA).

**FORGE is not deployed anywhere.** It is packaged and smoke-tested for self-hosting (M21).
Hosting needs Parth's approval because it costs money and makes FORGE public.

The native engine is deterministic: classification, dialogue state, retrieval, rules and
planning. It does not match a large language model and doesn't claim to. External models are
optional (bring your own key) and are used only when FORGE can't answer.

## Acceptance criteria

| # | PRD criterion | Status | Evidence |
| --- | --- | --- | --- |
| 1 | Register and log in | Verified | M4: Argon2id, cookie sessions, CSRF header, rate limits. Integration tests, plus the Playwright sign-up journey |
| 2 | Native FORGE engine without an external AI API | Verified | M9 to M13 merged. Intent evaluation 95% on held-out sentences (gated at 90% in CI), retrieval gate, techniques, planner. M22 acceptance test: with all outbound HTTP blocked and no model connected, the assistant answers knowledge, test-design, count and follow-up questions, and an agent task plans and runs after approval (`tests/integration/test_native_engine.py`) |
| 3 | Conversational context | Verified | M9 and M10: slot filling across turns, "it" refers to the project in focus, memory across conversations. Integration tests and a Playwright journey |
| 4 | Retrieve relevant QA knowledge | Verified | M11: 30 original articles, alias, full-text and rare-word search, cited answers. Retrieval top-3 is 97.5% on 40 questions |
| 5 | Connect an external AI provider | Verified | M14: Anthropic and OpenAI-compatible adapters (OpenAI, Gemini, Groq, OpenRouter, NVIDIA NIM, Ollama, custom). Keys encrypted with AES-GCM, SSRF guard (tightened in M20). Playwright journey against a fake compatible server. No real paid API was called |
| 6 | Agent plans and executes an approved task | Verified | M13: boundary and pairwise test-case tasks. The agent stops before writing, and approve and reject are audited. M17 adds draft defects that a person reviews |
| 7 | Create QA projects and test cases | Verified | M6 and M7: suites, steps with expected results, priorities, statuses. Plus Excel/CSV import and Excel/CSV/PDF/Word export (M13c) |
| 8 | Record and verify defects | Verified | M16: report from a failed result, PNG and log evidence, life cycle with fixed-in and verified-in builds, reopen count, triage help |
| 9 | Import Playwright results | Verified | M17: a real Playwright 1.65.2 report becomes a completed run. Distinct failures become draft defects that a person approves, rejects or merges |
| 10 | Installable PWA | Verified in Chromium | Manifest with 192, 512 and maskable icons. The service worker registers and caches only the app shell. Not yet installed on a physical phone |

## Beyond the 10 criteria

These were built because Parth asked for them, or because the first user is a fresher QA
tester:

- **Learning Lab (M18):** six missions with rule-based grading and specific feedback.
- **Activity tracking (M13b):** server-side XP, levels, streaks and achievements.
- **Test runs (M15):** runs that copy each case when they start.
- **Reports (M19):** project reports with findings and exports.
- **Control-centre UI:** mission control, HUD, command palette and bug capture, built by the
  redesign thread.
- **Responsive layout:** every page is checked at five viewports.

## Quality and security

| Area | Result |
| --- | --- |
| Backend tests | 527 passing, including 79 role-matrix cases, every workspace route in the isolation matrix twice, and an RLS check over every workspace table |
| Frontend tests | 78 passing (Vitest) |
| End-to-end | 150 passing (Playwright: journeys plus every page at 5 viewports) |
| Production stack | Images build. The stack starts from an empty database and `scripts/smoke-prod.sh` passes, in CI and locally |
| Static checks | ruff, mypy (strict), import-linter boundaries, oxlint, TypeScript |
| Dependencies | `pip-audit` and `pnpm audit` clean, both enforced in CI |
| Tenancy | `workspace_id` on every workspace table, repository scoping, and Postgres RLS. The API connects as a role that owns no table. A request into another workspace returns 404 |
| Security fixes during the build | M20: SSRF gap for shared address space (100.64.0.0/10). M17: secrets redacted from imported reports. M13c: formula injection guarded. M21: client IPs trusted only from the reverse proxy |

Numbers are from local runs on 5 December 2026. CI on GitHub is the authority (see
`docs/TEST_RESULTS.md`).

## By the numbers

- 22 milestones in 28 merged pull requests.
- 93 API operations.
- 28 architecture decision records.
- 30 knowledge articles and 6 Learning Lab missions.

## Known limits (honest list)

These are the most important. The full list with triggers is in `docs/TECHNICAL_DEBT.md`.

- **Single machine:** rate limiters live in process memory, and there is no high availability.
  Fine for a pilot.
- **No email:** no password reset, email verification or email invitations. These need an
  email provider, which is an approval item.
- **Native engine reach:** it understands the intents it was built for, at 95% on the
  evaluation set. Open-ended chat falls back to a connected model, or FORGE says it doesn't
  know.
- **Lexical search only:** knowledge search misses paraphrases that share no words with an
  article.
- **Grading checks structure:** the Learning Lab grades structure and rules, not the meaning
  of prose.
- **Reports are current-state only:** they are computed on each request, with no
  point-in-time snapshots.
- **PWA install:** not yet checked on a real Android or iOS device.
- **No licence file:** the repository is all rights reserved by default until Parth decides.

## Waiting on Parth (approval items)

1. **Hosting:** pick a provider. The recommendation is one VPS at about $12 to $24 a month
   (see `docs/DEPLOYMENT_GUIDE.md`). Provisioning and a public deploy need approval.
2. **Email provider**, for password reset, verification and invites.
3. **Licence** for the repository.
4. **Device lab** (designed in ADR 0017 and approved in principle): its build is the next
   larger feature after the MVP.
5. Open pull request **PR 12** is not from these milestones and is waiting on Parth.

## How to try it

Follow `docs/DEMO_GUIDE.md`. It takes about 15 minutes on your own computer, with no
accounts and no API keys.
