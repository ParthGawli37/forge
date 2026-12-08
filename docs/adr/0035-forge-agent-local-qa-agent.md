# ADR 0035: forge-agent, the local QA agent for live browsers and Android apps

- Status: Accepted
- Date: 2026-12-08
- Asked for by: Parth, 8 Dec 2026

## Context

Parth wants FORGE to work as his QA agent when no Claude session is available: drive a real,
visible browser (Chrome or any other) and Android apps (Appium on BlueStacks or any PC emulator)
to automate app workflows, run tests, generate cases and scenarios and write reports. It must
work for any website or Android app, not one product: TickBoxes (his internship's housing
society app) is only the first target. He also wants support for the Java and Python automation
tools QA teams already use (Selenium with TestNG or JUnit, Appium Java, pytest, Robot Framework).

Earlier decisions this builds on:
- ADR 0017 (device lab): a separately installed local agent (PRD FR-09) on the tester's PC,
  control through the backend, streams on loopback with backend-signed tickets.
- The 7 Dec audit (PR 38): FORGE cannot drive Claude in Chrome; BlueStacks exposes ADB.
- ADR 0033: tools declare an effect; anything reaching outside FORGE is `external` and asks
  unless the run is Autonomous.
- ADR 0034 (ALIE): self-healing locators as an independent package, Appium adapter planned.

The PRD keeps "complete mobile automation orchestration" out of the MVP. The MVP is done
(M1 to M22), and Parth asked for this explicitly, so it is now in scope as Phase 12.

## Decision

1. **One agent, installed on the tester's computer**: the `forge-agent` package
   (`backend/packages/forge-agent`, import `forge_agent`, CLI `forge-agent`). It is the agent of
   ADR 0017; the device lab's live viewing becomes one of its toolsets later. It lives in the
   backend's uv workspace (like ALIE) rather than a top-level `agent/` folder so it shares lint,
   types and CI; it still installs on its own (`uv tool install`).
2. **Independent of the backend.** It never imports `forge_core`, `testforge`, `forge_app` or
   `alie` (an import-linter contract and a test check this). It talks to FORGE only through a
   versioned protocol (QA2). It works fully offline.
3. **One step language for every surface.** Scenarios are plain-language lines (`open`,
   `type "x" into "Field"`, `click "Sign in"`, `expect text "..."`) or the same steps in JSON.
   Parsing is deterministic; unknown lines are refused with the line number and the closest
   known pattern. The browser driver comes first (QA1); the Android driver (QA4) implements the
   same `Driver` protocol, so a scenario such as "log in, open bills" can run on the web app and
   the Android app.
4. **Live browsers through Playwright (Python).** Chromium, Firefox and WebKit as bundled by
   Playwright, plus the Chrome and Edge already installed on the PC (`--browser chrome`), which
   need no download. Headed by default, so the tester watches it work. Each run uses a fresh
   throwaway profile, refuses downloads, and opens only `http(s)` addresses.
5. **Explainable, refusing element finding.** A target is tried as button, link, tab, menu item,
   checkbox, radio, label, exact text and test id, then looser "containing" matches. The first
   strategy with exactly one visible match wins and the report names it. Several matches fail
   the step and say so: the agent never clicks "the first one". Experts can pin a target with
   `css=`, `testid=`, `label=`, `placeholder=` or `text=`. ALIE healing plugs in later (AL12).
6. **Evidence and reports.** A screenshot after every step that ran (including the failing
   one), console errors, failed requests (HTTP 4xx/5xx) and page errors, with query strings
   removed. Reports are JSON (for FORGE to import in QA2) and an HTML page; the report folder (the page plus its `shots/`) is what you share, or `forge-agent pack` for FORGE.
7. **Secrets.** Values written `${env:NAME}` are read from the environment only when typed.
   They and anything typed into password-like fields are masked in descriptions, errors and
   reports. The page snapshot never reads field values.
8. **Exploration drafts cases deterministically.** The agent reads the page's controls with
   their accessible names and declared constraints (required, type, minlength, maxlength, min,
   max, options) and applies fixed test-design rules: happy path, required field, invalid email,
   boundary values, each option, links, unnamed controls. Each draft states its rule. Password
   boundaries are never drafted (they would put a literal password in a scenario).
9. **Order of work (Phase 12).** QA1 browser agent; QA2 connection to FORGE (pairing from ADR
   0017, a mission tool with effect `external`, results as test runs and draft defects); QA3 live
   view and run page in FORGE; QA4 Android via Appium and ADB (BlueStacks, emulators, USB
   phones); QA5 Java and Python tools (import JUnit, TestNG and Robot results; run existing
   Maven, Gradle, pytest and Robot suites through the agent; export scenarios as Selenium Java
   with TestNG, pytest with Playwright or Selenium, and Robot Framework); QA6 scenario
   generation from requirements (native rules, optional BYOK models); QA7 optional workflow
   packs (TickBoxes first, from Parth's material).

## Consequences

- A tester can automate any website today with a text file and no code, and see why each step
  found what it found.
- Playwright becomes a dependency of the agent (Apache 2.0). CI installs Chromium for the agent
  tests and sets `FORGE_AGENT_REQUIRE_BROWSER=1` so a missing browser fails rather than skips.
- Nothing is installed on Parth's PC without his go-ahead. Running on his PC needs `uv` and,
  for Chrome or Edge, nothing else.
- Departures: the PRD defers mobile automation orchestration and Selenium/Appium; the device lab
  (ADR 0017) said "manual testing only". Both change by Parth's request of 8 Dec 2026.
- Not done in QA1: connection to FORGE, live view in FORGE, Android, iframes and multiple tabs,
  file uploads, and ALIE healing. Recorded in TECHNICAL_DEBT.md.
