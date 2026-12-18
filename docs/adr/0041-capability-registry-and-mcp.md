# ADR 0041: Capability registry, allow/ask/deny, and Forge as an MCP connector

Status: Accepted (18 Dec 2026, MVP step 2 of the Forge vision plan)

## Context

Parth wants Forge to be a connector that Claude, GPT, Gemini CLI and agents such as Sentinel
work in. Step 1 (ADR 0040) gave them identities and tokens. They now need something to do, with
one policy and one audit trail whether they come through MCP or REST.

## Decision

- `forge_core.capabilities`: a `Capability` (name, title, description, effect, JSON Schema for
  arguments, async handler over `ToolEnv`) and a `CapabilityRegistry`. Effects reuse the runtime
  scale (`read`, `write_reversible`, `write_final`, `external`).
- Policy `decide(effect, grant)`: defaults read allow, writes ask, external deny. An Owner's grant
  per actor and capability (`app_actor_grants`) overrides it, except `write_final`, which is
  capped at ask. `invoke` checks the policy, then the arguments (a small JSON Schema subset), then
  runs. `ask` is refused with `needs_approval` until the Approvals inbox (step 5).
- TESTFORGE registers six read capabilities: projects, test cases and defects (list and get).
- One entry point, `forge_app.connect.call_capability`, audits every call
  (`capability.called` / `capability.refused`, with `agent_actor_id` and `via`).
- REST: `GET /api/ext/v1/capabilities`, `POST /api/ext/v1/capabilities/{name}`.
- MCP: `/api/mcp`, the official Python SDK's low-level server in stateless mode with JSON
  responses. It serves both the 2026-07-28 single-exchange protocol and the earlier handshake.
  A raw ASGI route under `/api/` so Caddy and the Vite proxy need no change; CSRF-exempt like
  `/api/ext/` because it only accepts bearer tokens. Denied tools are hidden from `tools/list`.
  The SDK's DNS-rebinding Host/Origin check is off: every request needs a bearer token a web
  page cannot know.
- Owners set permissions on the AI actors page; a new token shows ready-to-paste setup for
  Claude Code, Claude Desktop (via `mcp-remote`) and Gemini CLI.

## Consequences

- New capabilities (knowledge search, tasks, writes, code intelligence) are added once and appear
  in MCP and REST together.
- Every read by an AI client is audited; the audit table grows with use (retention is a later
  concern).
- Every attempt is audited: `capability.called`, `capability.refused` (policy) or
  `capability.failed` (unknown name, bad arguments, missing or foreign record).
- Grants are per actor and capability across the whole workspace. Per-project scoping of an
  actor comes with project roles; until then, give an actor its own workspace to limit it.
- Downgrading past this migration drops `app_actor_grants`; a later upgrade starts empty, so
  reads become allowed again. Revoke tokens before such a rollback.
- claude.ai and ChatGPT still need a public HTTPS URL with OAuth (step 7).
