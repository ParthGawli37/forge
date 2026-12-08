# forge-agent

FORGE's local QA agent. It runs test scenarios written in plain language in a real, visible
browser on your computer, takes a screenshot of every step, and writes an HTML and JSON report.
It works with any website, offline, with no AI key. Android apps (Appium on BlueStacks or any
emulator) come next with the same scenario files. Design: ADR 0035.

## Install (on your computer)

```bash
uv tool install ./backend/packages/forge-agent   # from a clone of the repository
# Google Chrome or Microsoft Edge already installed? Nothing else to download.
# Otherwise: uvx playwright install chromium
```

## Write a scenario

`login.forge`:

```text
scenario: Owner can sign in and see this month's bill
open https://staging.example.com/login
type "owner@example.test" into "Email"
type "${env:APP_PASSWORD}" into "Password"
click "Sign in"
expect text "Welcome"
expect "Family bills" to be visible
screenshot "bills"
```

| Step | Example |
| --- | --- |
| Open a page | `open https://example.com` |
| Type into a field | `type "text" into "Field"` or `fill "Field" with "text"` |
| Pick from a dropdown | `select "Option" in "Dropdown"` |
| Tick or untick | `check "I agree"`, `uncheck "Newsletter"` |
| Click a button or link | `click "Sign in"` (`tap` works too) |
| Press a key | `press "Enter"` or `press "Enter" in "Search"` |
| Check the page | `expect text "Paid"`, `expect no text "Error"`, `expect "Bills" to be visible`, `expect url contains "/home"`, `expect title "Home"` |
| Wait (0 to 30 s) | `wait 2 seconds` |
| Extra screenshot | `screenshot "after payment"` |

Targets are matched the way a person reads the page: button and link names, field labels,
placeholders, visible text, then test ids. If a name matches two visible elements, the step
fails and says so rather than guessing. Pin a target with `css=`, `testid=`, `label=`,
`placeholder=` or `text=`, for example `click "testid=pay-now"`.

Passwords: write `${env:NAME}` and set the variable before running. Values typed into
password-like fields are always masked in output.

## Run

```bash
forge-agent check login.forge                       # validate without a browser
APP_PASSWORD=... forge-agent run login.forge --browser chrome
forge-agent run login.forge --browser msedge --slow-mo 300
forge-agent explore https://example.com/signup       # draft test cases from a page
```

Browsers: `chrome`, `msedge` (installed on your PC), `chromium`, `firefox`, `webkit` (bundled by
Playwright). Add `--headless` to hide the window. Exit code 0 means passed, 1 a step failed,
2 the scenario or command is wrong. Reports go to `forge-reports/<time>-run/report.html`
unless you pass `--out`.

## Send results to FORGE

```bash
forge-agent pack forge-reports -o forge-runs.zip   # every run folder under forge-reports
```

In FORGE open a project's **Test runs**, choose **Import results > FORGE agent runs** and upload
`forge-runs.zip`. Each scenario becomes a result with its step outcomes; each failed scenario
becomes a draft defect with the failing screenshot attached, for you to approve or reject. The
ZIP holds only each run's `report.json` and the screenshots its steps name.

## Demo

`examples/society-billing/` is a small housing-society billing app (owner bills, bank
reconciliation, unreconcile with a reason, audit trail) with three scenarios:

```bash
cd backend/packages/forge-agent/examples/society-billing   # from the repository root
python -m http.server 8765 --bind 127.0.0.1 &
DEMO_ADMIN_PASSWORD=admin-pass forge-agent run admin-reconciliation.forge --browser chrome
```
