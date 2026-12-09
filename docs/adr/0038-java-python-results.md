# ADR 0038: Java and Python test tools: import their results, run their suites from the agent

- Status: Accepted
- Date: 2026-12-09
- Builds on: ADR 0024 (Playwright import and draft defects), ADR 0035 (forge-agent), ADR 0036

## Context

Parth asked for FORGE to support Java and Python automation tools as well (QA5). Testers already
have Selenium/TestNG, JUnit, pytest and Robot Framework suites; FORGE should take in their results
and help run them, not ask anyone to rewrite tests as `.forge` scenarios. Every one of these
tools can write results in a standard file: JUnit XML (Maven Surefire and Failsafe, Gradle, pytest
`--junitxml`, TestNG's own JUnit reports), TestNG's `testng-results.xml`, and Robot Framework's
`output.xml`.

## Decision

1. **Import into the Playwright pipeline, not a new one.** A parser in `testforge/xunit` turns
   these files into the same rows the Playwright import uses (`ParsedTest`), and
   `playwright_service.import_report(kind="xunit")` stores them: one completed run, one result per
   test, failures grouped by signature into draft defects, duplicates suggested, flaky detection
   from Surefire's `flakyFailure`. A new endpoint `POST .../imports/xunit` takes one file or a ZIP
   of them (Surefire writes one file per class). Reusing the pipeline keeps one review flow and
   one set of limits (20 MB, 20,000 tests, 50 drafts).
2. **Safe XML.** Files are parsed with defusedxml and any DTD is refused, so entities cannot
   expand or read local files. ZIPs are read in memory with entry, size and unpacked limits.
   `system-out`, `system-err` and `<properties>` are never read: they carry logs, environment and
   machine settings. Messages and traces go through the same secret redaction as Playwright.
3. **Drafts speak the tool's language.** The draft names the tool and gives the command that
   runs the one failing test again (`mvn test -Dtest=Class#method` or Gradle `--tests`,
   `pytest -k`, `robot --test`). A Robot draft names the innermost failing keyword. The failure
   location comes from the test's own stack frame (`CheckoutTest.java:42`, `test_login.py:18`)
   so failures group by where they happened.
4. **Sources.** Runs and drafts carry `junit`, `testng`, `robot`, or `xunit` for a mixed ZIP.
5. **`forge-agent suite maven|gradle|pytest|robot`.** The agent runs the project's own tool
   (preferring `mvnw`/`gradlew`), asks it for result files, and packs only files written by this
   run (newer than its start) into `forge-results.zip`. Arguments after `--` replace the default
   goal or target. The command is the tester's own, run without a shell; on Windows a `.cmd`
   wrapper goes through `cmd.exe`, which is acceptable because the arguments are the tester's.
6. **Exporting scenarios as code** (Selenium Java with TestNG, pytest, Robot) is QA5b, a
   separate PR.

## Consequences

- Any CI or IDE that writes JUnit XML can feed FORGE today, with no agent at all.
- Times without a zone (Surefire, Robot) are read as UTC: a run may show an hour off rather than
  no date. TestNG's `started-at` with a zone name (`IST`) is not parsed and shows no start.
- Test identity for flakiness is `classname::name` (Robot: its long name), so renaming a test
  starts a new history, as with Playwright.
