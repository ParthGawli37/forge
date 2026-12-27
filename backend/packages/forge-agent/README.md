# forge-agent

FORGE's local QA agent. It runs test scenarios written in plain language in a real, visible
browser on your computer, takes a screenshot of every step, and writes an HTML and JSON report.
It works with any website, offline, with no AI key. The same scenario files also run in
[Android apps](#android-apps-bluestacks-emulators-phones) through Appium. Design: ADR 0035 and 0037.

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

## Android apps (BlueStacks, emulators, phones)

The same scenarios run in an Android app through [Appium](https://appium.io) with the
UiAutomator2 driver. One-time setup on your computer: Node.js, then
`npm install -g appium` and `appium driver install uiautomator2`. Start it with `appium`.

```bash
forge-agent devices --connect 127.0.0.1:5555   # BlueStacks: turn on ADB in Settings > Advanced
forge-agent inspect --device 127.0.0.1:5555    # what is on screen, and how to name it
APP_PASSWORD=... forge-agent run login.forge --android --device 127.0.0.1:5555
forge-agent run login.forge --android --app com.example.app/.MainActivity
```

Extra steps for apps (the browser understands `swipe` and `scroll to` too):

| Step | Example |
| --- | --- |
| Start an installed app | `launch app "com.example.app"` |
| Swipe the screen | `swipe up` (also down, left, right) |
| Scroll a list to an item | `scroll to "Settings"` |
| System keys | `press back`, `go home`, `press "Enter"` |

Targets match the visible text, the accessibility label, the resource id (`login_button`
matches "Login button"), a field's hint or the label in front of it. Pin one with `id=`,
`desc=` or `text=`. Two matches fail the step, as in the browser. Your app's data is never
reset, and a screenshot is skipped when a secret is readable on screen (checked before and
after the capture, also when it is spread over several boxes). `inspect` saves the screen as it
is, so clear any personal or secret values from it first.

## Java and Python suites (Maven, Gradle, pytest, Robot Framework)

Already have Selenium/TestNG, JUnit, pytest or Robot tests? Run them through the agent and it
packs their results for FORGE:

```bash
forge-agent suite maven --dir C:\work\shop            # mvn -B test (mvnw if the project has it)
forge-agent suite maven --dir shop -- test -Dtest=LoginTest
forge-agent suite gradle --dir shop                    # gradlew test
forge-agent suite pytest --dir shop -- tests/ui -q     # adds --junitxml
forge-agent suite robot --dir shop -- tests            # writes output.xml only
```

Everything after `--` goes to the tool and replaces its default goal or target. Only result
files written by this run are packed, into `forge-results.zip` in the report folder. Import it
in FORGE under Test runs > Import results > Java and Python test results. Result files from any
other run (CI, your IDE) can be imported the same way, without the agent.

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
