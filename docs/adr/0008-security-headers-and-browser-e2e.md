# ADR 0008: Security headers and a browser end-to-end test in CI

- Status: Accepted
- Date: 2026-12-05

## Context

The PRD's non-functional requirements ask for a secure, tested product. Unit and integration
tests do not prove that the built PWA, the API and Postgres work together in a real browser, or
that headers reach the browser.

## Decision

1. **API headers** from a pure ASGI middleware on every response, errors included: `nosniff`,
   `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, COOP/CORP same-origin, a restrictive
   `Permissions-Policy`, `Cache-Control: no-store`, and `default-src 'none'` as CSP. HSTS only in
   production. `/api/docs` (not served in production) skips the CSP so Swagger UI loads.
2. **SPA CSP** `default-src 'self'` with no inline scripts or styles and no third-party origins,
   defined once in `vite.config.ts`. `vite preview` sends it; the production host must send the
   same (DEPLOYMENT_GUIDE).
3. **Playwright in CI** runs a journey against the built app, uvicorn and Postgres 18 with the
   non-owner role: sign up, project, suite, case with steps, filter, edit, sign out; a second
   user cannot see the first user's project (UI and API 404); CSP, manifest and service worker.
   The test fails on any page error or console error, which includes CSP violations.

## Consequences

- A change that breaks the real stack, or adds an inline script, fails CI.
- The e2e job adds about two minutes and runs after the backend and frontend jobs pass.
- Hosting must reproduce the SPA headers; that is checked in M21.
