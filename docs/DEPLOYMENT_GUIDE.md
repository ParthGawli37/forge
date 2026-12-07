# Deployment guide

Status: **ready to self-host, not deployed.** The production images and `compose.prod.yml` are
built and smoke-tested in CI (M21, ADR 0028). Nothing is hosted anywhere: renting a server or
deploying publicly needs Parth's approval.

## Local development

See the [README](../README.md): Docker Compose runs Postgres 18; the backend runs with uvicorn;
the frontend with Vite.

## Configuration

| Variable | Required | Example | Notes |
| --- | --- | --- | --- |
| `DATABASE_URL` | Yes | `postgresql+asyncpg://forge_app:pass@host:5432/forge` | The API's runtime role: must not own tables and must not have BYPASSRLS. Create it with `backend/scripts/db/create_app_role.sql` |
| `MIGRATION_DATABASE_URL` | Recommended | `postgresql+asyncpg://forge:pass@host:5432/forge` | The owner role Alembic uses; defaults to `DATABASE_URL` |
| `ENVIRONMENT` | No | `local`, `test`, `production` | `production` hides the interactive API docs |
| `LOG_LEVEL` | No | `INFO` | |
| `SESSION_COOKIE_SECURE` | No | `true` | Must stay `true` in production (HTTPS). `false` only for plain-http local development |
| `SESSION_TTL_HOURS` | No | `336` | Session lifetime (14 days) |
| `PROVIDER_KEYS_ENCRYPTION_KEY` | To save model API keys | `python -c "from forge_core.secrets import generate_key; print(generate_key())"` | AES-256 key for provider API keys (ADR 0021). Keep it secret and backed up: without it saved keys can't be used. Rotate by putting a new key first, comma-separated, and re-saving keys |
| `ALLOW_PRIVATE_PROVIDER_URLS` | No | `true` | Lets provider addresses point at this machine or a private network (Ollama, LM Studio). Defaults to true only when `ENVIRONMENT=local` |
| `REGISTER_LIMIT_PER_HOUR` | No | `10` | Sign-ups per client IP per hour. Raised only for automated end-to-end runs |
| `FORWARDED_ALLOW_IPS` | Behind a proxy | `*` in `compose.prod.yml` | Read by uvicorn: which peers may set `X-Forwarded-For`. The image defaults to `127.0.0.1`. Use `*` only when the API is reachable solely from the reverse proxy (as in the compose file), otherwise clients could fake their IP and dodge the login limits |
| `PASSWORD_AUTH_ENABLED` | No | `true` | Email and password sign-up and login. `false` = Google only (needs Google configured). The API refuses to start with no sign-in method |
| `GOOGLE_CLIENT_ID` | For Google sign-in | `1234-abc.apps.googleusercontent.com` | From your Google Cloud OAuth client (below). Google is offered only when this, the secret and `PUBLIC_BASE_URL` are all set |
| `GOOGLE_CLIENT_SECRET` | For Google sign-in | (secret) | Stays on the server; never sent to the browser or logged |
| `PUBLIC_BASE_URL` | For Google sign-in | `https://forge.example.com` | The address people open FORGE at. The Google redirect URI is `PUBLIC_BASE_URL` + `/api/v1/auth/google/callback` |
| `LOCAL_MODE` | No | `false` | `true` skips the login page: every visit is the install's owner. Only for one person on their own computer, with both `HTTP_PORT` and `HTTPS_PORT` bound to `127.0.0.1`. Never on a server |
| `RUN_WORKER_ENABLED` | No | `true` | Each API process runs a background worker that executes queued agent runs (ADR 0032). Several processes are safe (leases, `SKIP LOCKED`). Turn off only if a separate worker process takes over |
| `LOCAL_OWNER_NAME` | No | `Parth` | Name of the owner account local mode creates on an empty database |
| `SITE_ADDRESS` | For `compose.prod.yml` | `forge.example.com` | Caddy's site address. A domain gets automatic HTTPS (Let's Encrypt); `:80` is for a local check only |

Secrets come only from the environment. Nothing secret is committed or sent to the frontend.

## Sign in with Google (M24, ADR 0030)

FORGE talks to Google itself: no Google script on the page, and the client secret stays on the
server. Creating the OAuth client is done in your own Google account (free); FORGE never does it.

1. Open <https://console.cloud.google.com/>, create (or pick) a project, for example "FORGE".
2. **APIs & Services → OAuth consent screen** (called **Google Auth Platform** in newer
   consoles): choose **External**, enter the app name "FORGE", your support email and developer
   email. Scopes: `openid`, `email`, `profile` only (no sensitive scopes, so no Google review).
   While the app is in **Testing**, add each Google account that may sign in under
   **Test users**; publish it when anyone should be able to sign in.
3. **Credentials → Create credentials → OAuth client ID**, type **Web application**.
   - **Authorized JavaScript origins:** not needed (FORGE has no Google script). Leave empty.
   - **Authorized redirect URIs:** exactly `PUBLIC_BASE_URL/api/v1/auth/google/callback`, for
     example `http://localhost:8080/api/v1/auth/google/callback` for the local production
     stack, `http://localhost:5173/api/v1/auth/google/callback` for Vite development, or
     `https://forge.example.com/api/v1/auth/google/callback` when hosted. Google allows
     `http` only for `localhost`.
4. Copy the client ID and secret into your env file (`.env.demo`, `.env.production` or `.env`):

   ```bash
   GOOGLE_CLIENT_ID=1234-abc.apps.googleusercontent.com
   GOOGLE_CLIENT_SECRET=...
   PUBLIC_BASE_URL=http://localhost:8080
   ```

5. Restart the API (`docker compose -f compose.prod.yml --env-file .env.demo up -d api`).
   `GET /api/v1/auth/methods` now shows `"google": true` and the login page shows
   **Continue with Google**.
6. Check: sign in with a test user; you land on mission control. An account that already has a
   password with the same email is not merged: log in with the password, open **Account** and
   press **Connect Google**.
7. Optional, hosted only: `PASSWORD_AUTH_ENABLED=false` for Google-only sign-in.

If Google says `redirect_uri_mismatch`, the redirect URI in step 3 and `PUBLIC_BASE_URL` differ
(scheme, port or trailing path). Errors on FORGE's side come back to the login page with a plain
message; the API logs `google_sign_in_refused` with a reason code and never a token or email.

## Headers the frontend host must send

The API sets its own headers (`platform/security_headers.py`). Whatever serves the built SPA
must send these, defined in `frontend/vite.config.ts` (`CSP`, `SPA_HEADERS`) and checked by the
end-to-end test against `vite preview`:

- `Content-Security-Policy: default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; manifest-src 'self'; worker-src 'self'; object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'`
- `X-Content-Type-Options: nosniff`
- `Referrer-Policy: strict-origin-when-cross-origin`
- `Permissions-Policy: camera=(), microphone=(), geolocation=(), payment=()`
- `Strict-Transport-Security: max-age=63072000; includeSubDomains` (HTTPS only)

Serve `/api/` from the same origin (reverse proxy) so the session cookie stays first-party and
`connect-src 'self'` holds. `sw.js` must be served with `Cache-Control: no-cache`.

## Production on one machine (M21)

The supported shape is one Linux machine running Docker, with four containers from
`compose.prod.yml`:

| Service | Image | Job |
| --- | --- | --- |
| `db` | `postgres:18` | Data. Creates the non-owner runtime role on first start |
| `migrate` | `forge-api` | Runs `alembic upgrade head` as the owner role, then exits. The API starts only after it succeeds |
| `api` | `forge-api` (`backend/Dockerfile`) | FastAPI under uvicorn, non-root user, health check, trusts forwarded headers only from Caddy |
| `web` | `forge-web` (`frontend/Dockerfile`) | Caddy serving the PWA with the CSP, proxying `/api/` on the same origin, automatic HTTPS |

Only `web` publishes ports (80 and 443). The API and database stay on the internal network.

### First start

1. Point a DNS name at the machine (an A record), and open ports 80 and 443.
2. `cp .env.production.example .env.production` and replace every value. Use long random
   passwords. Generate `PROVIDER_KEYS_ENCRYPTION_KEY` if model keys will be saved.
3. `docker compose -f compose.prod.yml --env-file .env.production up -d --build`
4. Check: `scripts/smoke-prod.sh https://your.domain` (the sign-up step creates a test user;
   delete it afterwards or run the script against a staging copy).

### Upgrades

`git pull`, then the same `up -d --build`. `migrate` applies new migrations before the new API
starts. Migrations are reviewed and tested downgrade-and-upgrade in CI, but take a backup
first.

### Backups and restore

- Nightly: `docker compose -f compose.prod.yml exec -T db pg_dump -U forge -Fc forge > forge-$(date +%F).dump`,
  copied off the machine. Keep 14 days.
- Restore into an empty database: `pg_restore -U forge -d forge --no-owner --role=forge forge-YYYY-MM-DD.dump`,
  then run `backend/scripts/db/create_app_role.sql` so the runtime role has its grants.
- Back up `PROVIDER_KEYS_ENCRYPTION_KEY` separately from the dump. Without it, saved model keys
  can't be decrypted. That is by design.

### Using a managed Postgres instead

Remove the `db` service, set both URLs to the provider's database, and run
`create_app_role.sql` once as the owner. The provider must allow a non-owner role without
`BYPASSRLS`. Neon and Supabase do.

### Verified

CI job "Production images build and pass the smoke test" builds both images, starts the
stack from an empty database, and runs `scripts/smoke-prod.sh`. The script checks:

- health through Caddy
- SPA headers and fallback
- `sw.js` not cached
- API headers, with docs hidden in production
- sign-up, CSRF and project creation as the runtime role
- that a client sending its own `X-Forwarded-For` can't dodge the login limit

Locally we also showed that two different clients behind Caddy get separate login limits.

## Hosting options (comparison only; nothing provisioned)

Budget from the project: under about $25 a month, and no spend without Parth's approval.
Prices below were checked on 5 Dec 2026 and change often. Check the provider's page before
deciding.

| Option | What you run | Approx. monthly cost | Fit |
| --- | --- | --- | --- |
| **One VPS (recommended)**: e.g. DigitalOcean Basic 2 GiB / 1 vCPU, or a Hetzner CPX-class server | All four containers above | DigitalOcean $12 (2 GiB) or $24 (4 GiB); Hetzner CPX22 (4 GB) about €20 after its 2026 price rise | Simplest, matches CI exactly, one bill. You own updates and backups |
| VPS + managed Postgres (Neon) | `api` + `web` on the VPS, database at Neon | VPS as above + Neon Free (1 GB storage per project, 100 compute-hours per month) or usage-based Launch (Neon estimates ~$15 for a small, intermittent database) | Managed backups and branching. Extra network hop; free tier fits a pilot |
| Platform as a service (Render, Railway, Fly.io) | Two services + their Postgres | Usually $15 to $40 for always-on service and database | Less to operate, more per unit, and their proxies need `FORWARDED_ALLOW_IPS` set to their ranges |

Recommendation: a 2 GiB VPS running `compose.prod.yml`, with nightly `pg_dump` copied
off-site. It stays within budget and is exactly what CI tests. Next step, after Parth
approves, is to pick a provider and region, create the server, and follow "First start".

Sources: [DigitalOcean Droplet pricing](https://www.digitalocean.com/pricing/droplets),
[Hetzner 2026 price increase (Findstack)](https://findstack.com/resources/hetzner-price-increase-2026),
[Neon pricing](https://neon.com/pricing).
