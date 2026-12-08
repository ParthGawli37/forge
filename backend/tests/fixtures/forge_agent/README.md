Real `report.json` files written by `forge-agent run --browser chrome --headless` (QA1) against
the society-billing demo in `packages/forge-agent/examples`, on 8 Dec 2026:

- `passed-report.json`: `owner-bills.forge`, 8 steps passed.
- `failed-report.json`: `owner-bills.forge` with step 7 changed to expect "Overdue penalty",
  so step 7 fails and step 8 is skipped.

Screenshots are left out to keep the repo small; tests pair the reports with tiny PNGs.
