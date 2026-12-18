# FORGE demo guide

A 15-minute walk through every MVP feature on your own computer. You need no accounts, no API
keys and no internet after the first build. Each step names the PRD criterion it shows.

## 1. Start FORGE (about 5 minutes the first time)

You need Docker Desktop. On Windows, run these commands in a WSL2 Ubuntu terminal. From the
repository folder:

```bash
cat > .env.demo <<'EOF'
POSTGRES_USER=forge
POSTGRES_PASSWORD=demo-owner-password
POSTGRES_DB=forge
APP_DB_USER=forge_app
APP_DB_PASSWORD=demo-app-password
SITE_ADDRESS=:80
SESSION_COOKIE_SECURE=false
HTTP_PORT=8080
HTTPS_PORT=8443
EOF
docker compose -f compose.prod.yml --env-file .env.demo up -d --build
```

Open <http://localhost:8080>. This is the production setup running over plain http on your
machine, with the same containers CI tests. `.env.demo` is git-ignored. Stop FORGE with
`docker compose -f compose.prod.yml --env-file .env.demo down`. Add `-v` to also delete the
demo data.

**On Windows, one command.** With Docker Desktop installed, run `forge` in the repo folder
(for example `C:\FORGE\forge\forge`). The first run writes `.env.demo` with random passwords,
an encryption key for model keys and local mode, builds FORGE and opens it in your browser.
`forge stop`, `forge status`, `forge logs` and `forge update` do the rest; `forge help` lists
them. An existing `.env.demo` is kept.

For development with live reload, follow the README's "First run" instead.

**No login while you try FORGE (local mode).** Add these lines to `.env.demo` and change
`HTTP_PORT` and `HTTPS_PORT` so only this computer can reach FORGE (both ports, or another
device on your Wi-Fi could reach the other one):

```bash
LOCAL_MODE=true
LOCAL_OWNER_NAME=Your name
HTTP_PORT=127.0.0.1:8080
HTTPS_PORT=127.0.0.1:8443
```

Then `docker compose -f compose.prod.yml --env-file .env.demo up -d`. Opening
<http://localhost:8080> goes straight to mission control as the install's owner (your first
account if you already made one). Turn it off again before anyone else could reach the port.
To sign in with Google instead, see DEPLOYMENT_GUIDE "Sign in with Google".

## 2. The tour

| # | Do this | What you should see | PRD |
| --- | --- | --- | --- |
| 1 | **Create account** with any email and a password of 12 or more characters | Mission control: your workspace, XP 0, the Projects panel | AC 1 |
| 2 | Create the project **Checkout**, open it, and click **New test case**. Add "Pay by card" with two steps, each with an expected result. Set it to **ready** | The case is listed. A toast shows the XP. Readiness rises on the project card | AC 7 |
| 3 | Open **Assistant**, press **New conversation** and ask: `what is the difference between smoke and sanity testing?` | An answer that names its source article. No model is connected, so FORGE answered itself | AC 2, AC 4 |
| 4 | Ask: `How many test cases does checkout have?`, then `show me the ready test cases in it` | The count, then the list. "it" was understood as Checkout | AC 3 |
| 5 | Ask: `boundary values between 1 and 100` | The values around each edge (0, 1, 2 and 99, 100, 101) with the reasoning | AC 2 |
| 6 | Open **Runs** (the agent). Choose Checkout, field `Quantity`, minimum 1, maximum 10, then **Plan run** | "Approval needed" with a preview of every case. Nothing is saved yet. Press **Approve**: "Created 6 draft test cases", and they appear in Checkout | AC 6 |
| 7 | In Checkout open **Test runs**, then **Start run**. Fail "Pay by card" with a note, then **Report defect** | The defect form is filled from the failed steps. Severity is suggested with reasons | AC 8 |
| 8 | On the defect, attach a PNG screenshot. Move it to *open*, *in progress*, then *fixed* with a build number, then **Verify fix** | The life cycle, the evidence preview and the verified build | AC 8 |
| 9 | In **Test runs** use **Import report**: pick `backend/tests/fixtures/playwright/checkout-report.json` | "14 tests, 8 passed, 4 failed, 2 skipped, 2 flaky; 2 new draft defects". Click **Review draft defects** and approve one | AC 9 |
| 10 | Open the project **Report**, then **PDF** | Findings (critical defects, pass rate, flaky test), the run trend and defects per week. The PDF has the same numbers | FR-06 |
| 11 | Open **Learning Lab** and try "Read a Playwright failure". Answer wrongly first, then correctly | Feedback per criterion, then "Passed: 100%" and +25 XP | FR-08 |
| 12 | Open **Models** (owner only) | Where a provider key would go (Anthropic, OpenAI, Gemini, Groq, OpenRouter, NVIDIA NIM, Ollama). Saving a key needs `PROVIDER_KEYS_ENCRYPTION_KEY` in `.env.demo`. Calling a paid API is your choice, and FORGE never needs one | AC 5 |
| 13 | In Chrome or Edge, use the install icon in the address bar | FORGE opens as its own window | AC 10 |

Optional extras:

- Press **Ctrl+K** for the command palette.
- Open **Import or export** to download your cases as Excel and import them back.
- **Activity** shows your timeline and streak.

## 3. If something goes wrong

- **Page doesn't load:** run `docker compose -f compose.prod.yml --env-file .env.demo ps`.
  All services should be *healthy* or *running*, and `migrate` should have exited 0. Look
  at the API with `... logs api`.
- **Login loops back to the sign-in page:** check that `.env.demo` has
  `SESSION_COOKIE_SECURE=false`. Over plain http the browser drops a secure cookie.
- **Port 8080 is busy:** change `HTTP_PORT` in `.env.demo`.
- **Automated check:** `scripts/smoke-prod.sh http://localhost:8080` runs the same checks as
  CI.
