# ADR 0036: Agent runs reach FORGE by upload first; pairing comes with the live view

- Status: Accepted
- Date: 2026-12-08
- Builds on: ADR 0024 (Playwright import and draft review), ADR 0023 (defect evidence),
  ADR 0035 (forge-agent)

## Context

QA2 in the roadmap bundled three things: agent results as FORGE test runs, failures as draft
defects with screenshots, and a live connection (pairing, a mission tool with effect
`external`). The live connection needs a new kind of credential: an agent on the tester's PC
acting for a user without a browser session. FORGE today only has cookie sessions with a CSRF
header. Adding a long-lived machine credential is a security change that deserves its own
design, and it is only useful once FORGE can start and watch a run (QA3, the live view).

## Decision

1. **Split QA2.** QA2 (this ADR) brings results in by upload. Pairing and the mission tool move
   to QA3, where the device lab design (ADR 0017: backend-signed single-use tickets, loopback
   streams) is implemented together with the live view.
2. **One endpoint, two shapes.** `POST /w/{ws}/projects/{p}/imports/forge-agent` takes a single
   `report.json` or a ZIP of run folders. `forge-agent pack` builds that ZIP with only each
   run's `report.json` and the screenshots its steps name.
3. **Model.** One upload is one completed test run (`source = "forge-agent"`). Each scenario is
   one result; its steps are the scenario's steps with per-step outcomes (skipped after a
   failure is shown as blocked). Same file twice returns the first run (sha256, as ADR 0024).
4. **Drafts.** A failed scenario is a draft defect, signed by scenario, failing action, and the
   normalised step and error text, so a later run that fails the same way is not drafted again
   and an open defect is suggested as a merge. The failing step's screenshot (or the last one
   before it) and a page-evidence log (page errors, console errors, failed requests) are
   attached as defect evidence through the ADR 0023 checks.
5. **Reading the ZIP.** Never extracted to disk. Limits: 20 MB upload, 60 MB unpacked, 2,000
   entries, 200 runs, 5 MB per report or screenshot. Only paths a step names inside its own run
   folder are read; absolute paths, `..` and backslashes are ignored. Text goes through the
   Playwright importer's secret redaction on top of the agent's own masking.

## Consequences

- Parth can run scenarios on his PC today and bring the results into FORGE with two commands.
- Screenshots are stored in the database (as all evidence, ADR 0023); only failing scenarios
  store one, so a 200-run upload stores at most 50 drafts' worth.
- No machine credential exists yet: an upload is always made by a signed-in person.
