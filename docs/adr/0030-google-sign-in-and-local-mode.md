# ADR 0030: Sign in with Google (OpenID Connect) and a single-user local mode

- Status: Accepted
- Date: 2026-12-06

## Context

Parth asked (6 Dec 2026) to sign in "directly using Google accounts" instead of an email and
password, and then, while he evaluates the product on his own computer, to skip the login and go
"straight to the dashboard". He confirmed both: Google sign-in in the product, no login for now
on his local copy.

Until now FORGE had one method: email and password (Argon2id), with an opaque session token in
an httpOnly cookie and only its SHA-256 stored (ADR 0004). The PRD requires "multi-user
registration and authentication" and acceptance criterion 1, "a user can register and log in".
The SAD lists authentication as a platform concern. Neither names a method, so Google sign-in
fits both. Removing authentication altogether would contradict criterion 1 and the
multi-user workspaces (MVP-003), and would leave any reachable copy open to anyone.

## Decision

### Sign in with Google

- **OpenID Connect authorization code flow with PKCE (S256), server-side.** The browser goes to
  `GET /api/v1/auth/google/start`, which redirects to Google. Google sends it back to
  `GET /api/v1/auth/google/callback` with a code. The backend exchanges the code with the client
  secret and the PKCE verifier, verifies the ID token and issues the same session cookie as a
  password login. The frontend never sees a Google token, and the client secret never leaves the
  server. No new frontend dependency, no Google script on our pages, CSP unchanged.
- **ID token checks:** RS256 only (the token's own `alg` is never trusted, so no `none` and no
  HS256 key confusion), signature against Google's published keys (cached for an hour,
  refetched at most once a minute when Google rotates), issuer, audience (our client id), `azp`,
  expiry and issue time with 60 seconds of leeway, and the `nonce` this server generated.
- **State bound to the browser.** `start` stores the SHA-256 of a random `state` with the nonce,
  PKCE verifier, return path and expiry (10 minutes) in `app_oauth_states`, and puts the raw
  state in a short-lived httpOnly, SameSite=Lax cookie scoped to `/api/v1/auth/google`. The
  callback requires the query `state` to equal the cookie and deletes the row before the code
  exchange. That stops login CSRF (an attacker sending a victim their own callback link), replay
  and stale links.
- **Identity matching by Google's `sub`, never by email.** `app_user_identities` holds
  (provider, subject) with a unique constraint. The email is kept for display only.
- **No automatic linking to an existing password account.** FORGE does not verify the email of a
  password account, so whoever registered `x@gmail.com` may not own it. Linking it on Google
  sign-in would let that person keep a password into the real owner's account
  ("pre-account takeover"). Instead the sign-in is refused with `google_account_exists`, and the
  account's owner connects Google from the new **Account** page while signed in
  (`intent=link`). A Google account links to one user, and a user to one Google account.
- **New accounts need `email_verified: true`** and get a personal workspace, like registration.
  Their password hash is NULL, so password login can never succeed for them.
- **The redirect URI comes from `PUBLIC_BASE_URL`, never from the request's Host header**, and
  the return path accepts only same-site paths (no `//host`, schemes or backslashes).
- **Configuration only from the environment:** `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`
  (a `SecretStr`), `PUBLIC_BASE_URL`. Google is offered only when all three are set.
  `GET /api/v1/auth/methods` tells the login page which methods exist.
- **Endpoints are constants** from Google's discovery document (checked on 6 Dec 2026), not
  discovered per request.
- **Library:** PyJWT with `cryptography` for JWT and JWK handling, `httpx` for the two HTTP
  calls. The flow itself is about 200 lines we own and test; a full OAuth framework (Authlib)
  would add more surface than one provider needs.

### Email and password stay, as a switch

`PASSWORD_AUTH_ENABLED` (default `true`). Google is the primary button; the email form is the
fallback. Self-hosted, offline and demo installs have no Google client, and the end-to-end
tests use passwords. A hosted install can set it to `false` for Google only. Settings refuse to
start an install with no sign-in method at all.

### Local mode (no login page)

`LOCAL_MODE` (default `false`). The login page asks `POST /api/v1/auth/local`, which signs the
browser in as the install's owner (the earliest active account; created on first use with
`LOCAL_OWNER_NAME`), and goes straight to the dashboard. Log out is hidden because it would
sign straight back in. Guards: the request must name a localhost host (`localhost`,
`127.0.0.1`, `[::1]`) and come from a loopback or private address (Docker's port mapping makes
the browser appear as the bridge address). This is defence in depth, not authentication:
anyone who can reach the port can forge a Host header, so local mode is only for a computer
whose port is bound to `127.0.0.1` (DEMO_GUIDE shows how).

## PRD and SAD

- PRD criterion 1 still holds on every normal install: register and log in with a password, or
  with Google. Local mode is an opt-in evaluation setting, off by default. Recorded in
  ARCHITECTURE_DECISIONS "Departures".

## Consequences

- Two new tables (`app_user_identities`, `app_oauth_states`), `app_users.password_hash` becomes
  nullable. The downgrade gives password-less accounts an unusable hash rather than deleting them.
- Creating the Google OAuth client is an external account step for Parth (DEPLOYMENT_GUIDE).
  Until then Google is simply not offered.
- Tests use a fake Google behind `httpx.MockTransport` that signs real RS256 tokens, so the real
  verification code runs. A live Google sign-in has not been exercised yet.
- Not done yet (TECHNICAL_DEBT): disconnecting Google, setting a password on a Google-only
  account, a shared store for pending sign-ins across several backend instances (the table is
  already shared; rate limits are not).
