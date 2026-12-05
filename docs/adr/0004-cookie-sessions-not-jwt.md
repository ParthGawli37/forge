# ADR 0004: Server-side sessions in an httpOnly cookie, not JWTs

- Status: Accepted
- Date: 2026-12-05

## Context

FR-01 asks for secure multi-user authentication and sessions. The frontend is a first-party
SPA served from the same site as the API. The SAD requires password hashing and rate limiting.

## Decision

1. **Passwords:** Argon2id via argon2-cffi with its RFC 9106 defaults. Length 12 to 128, no
   composition rules (NIST SP 800-63B). Hashes upgrade automatically on login when parameters rise.
2. **Sessions:** a 256-bit random token in a cookie that is `HttpOnly`, `Secure`
   (configurable for local http), `SameSite=Lax`, path `/`, 14-day lifetime. The database stores
   only its SHA-256 in `app_sessions`.
3. **Logout and revocation** delete the session row, so a copied cookie stops working at once.
4. **CSRF:** SameSite=Lax plus a required `X-Forge-CSRF` header on every state-changing `/api/`
   request, checked by middleware. CORS stays closed.
5. **Enumeration:** wrong password and unknown email return the same 401 body, and unknown emails
   are verified against a dummy hash so timing matches. Registration does reveal that an email
   exists (409); that trade-off is accepted for usability and covered by rate limits.
6. **Rate limits (per process):** login 20 per 5 minutes per IP and 10 per 15 minutes per email;
   register 10 per hour per IP. 429 with `Retry-After`.

## Consequences

- Every authenticated request reads one session row (indexed). `last_seen_at` is written at most
  every 15 minutes to avoid turning reads into writes.
- No token refresh logic, no signing keys to rotate, nothing for JavaScript to steal.
- A mobile or third-party client would need a token mechanism later (personal access tokens).
- Rate limits reset on restart and are per instance (TECHNICAL_DEBT.md).

## Alternatives considered

- **JWT in localStorage:** readable by any XSS, and cannot be revoked before expiry.
- **JWT in a cookie:** removes the XSS issue but still needs a deny-list to revoke, at which point
  it is a session with extra steps.
- **Hosted auth (Auth0, Clerk, Supabase):** less code, but a paid dependency and vendor lock-in
  for a core concern; can be revisited for SSO later.
