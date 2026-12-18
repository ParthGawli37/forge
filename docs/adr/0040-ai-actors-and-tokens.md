# ADR 0040: AI actors with their own tokens, and a bearer-token external API

- Status: Accepted
- Date: 2026-12-18
- Builds on: ADR-003 (tenancy), ADR 0033 (tool effects and autonomy)
- Plan: [Forge vision, architecture and MVP review](https://claude.ai/artifact/H7QDibtKNtKK7uAR6CQXdq), MVP step 1, approved by Parth 18 Dec 2026

## Context

Forge becomes the shared operational memory for Parth's projects, used by people, LLM clients
(Claude, GPT, Gemini) and agents (Sentinel, future custom agents). Every non-human collaborator
needs its own identity, credential, limits and history, so that an action is always attributable
and a leaked credential can be revoked without touching anyone else's.

## Decision

1. **Actors** (`app_actors`): kind `llm_client`, `agent` or `service`; a name unique in the
   workspace; free-text provider; a **responsible person** (the Owner who created it). People
   stay users with memberships; actors are only the non-human collaborators.
2. **Tokens** (`app_actor_tokens`): `fgt_` + 256 random bits, shown once; only the SHA-256 is
   stored, plus an 12-character prefix for display. Expiry 30, 90 (default) or 365 days, or none;
   at most 10 active per actor; revocable. Owners manage actors and tokens; Members can list actors.
3. **External API** at `/api/ext/v1`, authenticated only by `Authorization: Bearer`. A token
   resolves to its actor and workspace, and stops working when it is revoked or expired, the actor
   is disabled or deleted, or the responsible person is inactive or leaves the workspace. Requests
   act on behalf of that person with a **Member's rights at most**, never an Owner's. The session
   cookie does not open this API and a token does not open `/api/v1`. CSRF headers are not
   required under `/api/ext/` because no cookie is read there.
4. **Audit**: `core_audit_events` gains `agent_actor_id` (the actor that acted; `actor_id` stays
   the person) and `via` (`api`, `mcp`; NULL for the UI). Actor and token changes are audited
   without secrets.
5. **No row-level security on the two tables**: like memberships and sessions they are tenancy
   machinery read before a workspace is chosen, so the service filters every query by workspace.

## Consequences

- Step 2 (capability registry, REST and MCP tools) builds on `ActorCtx` and the audit columns.
- Per-actor capability grants (allow, ask, deny) and project scoping come with the capability
  registry, where there is something to grant.
- OAuth for web clients (claude.ai, ChatGPT) is later; tokens serve local clients and agents now.
