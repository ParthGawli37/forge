# ADR 0027: Security baseline for the MVP (M20 pass)

- Status: Accepted
- Date: 2026-12-05

## Context

M20 is the security and regression pass before packaging (M21). The checks already in place
were:

- workspace isolation (an isolation matrix over every route, plus RLS with a non-owner role)
- cookie sessions with Argon2id
- a CSRF header
- strict security headers and CSP
- upload size caps
- formula-injection guards
- secret redaction in imports

The pass looked for what was missing.

## Decision

1. **Role matrix test.** Every route in the isolation matrix is called with a Member's session
   in the Owner's workspace:
   - Workspace administration and model connections must answer 403.
   - Deleting another person's defect or evidence, and approving another person's agent run,
     must answer 403.
   - Every other route must not answer 403 or a server error.

   A new route is classified as soon as it joins the isolation matrix, which the route
   meta-test already requires.
2. **SSRF guard: "private" means "not globally routable".** `ip.is_private` misses shared
   address space (100.64.0.0/10). That range holds Alibaba Cloud's metadata service
   (100.100.100.200), carrier NAT and Tailscale addresses, and those addresses were accepted as
   public. Now any address that isn't global needs `ALLOW_PRIVATE_PROVIDER_URLS`. Link-local
   addresses (including the IPv4-mapped and NAT64 forms of 169.254.169.254) stay refused
   always.
3. **Per-user limits on costly endpoints** (`forge_app/limits.py`):
   - 30 per minute for assistant messages and provider check or try, since these may spend
     the workspace's own model credit.
   - 30 per minute for spreadsheet and evidence uploads.
   - 20 per minute for exports (PDF and Word rendering).

   The answer is a 429 with `Retry-After`. Limits are in-process, like the login limits.
4. **Only the migration role can change the schema version.** After every migration run,
   `migrations/env.py` revokes write access on `alembic_version` from every other role.
   Default privileges had granted it to the runtime role. A test checks this.
5. **Dependency audits in CI:**
   - The backend runs `pip-audit` over the locked requirements.
   - The frontend runs `pnpm audit --audit-level moderate`.
   - Four moderate advisories in build-time `glob` and `minimatch` (pulled in by
     `vite-plugin-pwa`'s `workbox-build`) are fixed with pnpm overrides. The PWA build is
     unchanged.

   A newly published advisory will fail CI on purpose. That is the signal to update.

## Not done here (needs approval or hosting)

- **Password reset and email verification:** these need an email provider, which is an
  approval item.
- **Trusted-proxy client IPs:** these depend on the hosting choice and are in M21's deployment
  guide.
- **DNS rebinding window:** the provider destination is checked on every use, but httpx
  resolves the name again when it connects. Only Owners can set URLs. Pinning the checked
  address in a custom transport is recorded as technical debt.

## Consequences

Authorization rules are now pinned by tests in both directions: too open and too strict. CI
can turn red without a code change when an advisory is published, which is intended.
