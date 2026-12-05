# ADR 0021: Bring-your-own-key model providers with encrypted keys

- Status: Accepted
- Date: 2026-12-05

## Context

PRD criterion 5: connect an external AI provider. Parth wants FORGE's own engine **and** a
harness that takes the user's own key for any provider, whether a local Ollama or a hosted
model such as Claude, GPT or Gemini. ADR 0003 defined the `ModelProvider` contract. MVP ADR-001
says models are optional tools; FORGE never claims to be a language model itself.

## Decision

- **Two adapters cover the list.** `OpenAICompatibleProvider` handles OpenAI, Google Gemini
  (OpenAI-compatible endpoint), Groq, OpenRouter, NVIDIA NIM, Ollama, and any compatible server
  ("custom": LM Studio, vLLM, a company gateway). `AnthropicProvider` handles the Messages API.
  Both use httpx, never follow redirects, and map HTTP failures to the contract's errors (auth,
  rate limit, unavailable, refused) without ever echoing request headers. The catalogue in
  `forge_core/providers/catalog.py` fixes each preset's base URL; only Ollama and "custom"
  accept an address.
- **Workspace connections, Owner-managed.** `core_provider_connections` (RLS) has a kind, a
  label, a model and a base URL, plus the key **encrypted** with AES-256-GCM. The workspace id
  is bound as associated data. The key comes from `PROVIDER_KEYS_ENCRYPTION_KEY` (comma-separated
  for rotation; key ids in the ciphertext). The API returns only `has_key` and the last four
  characters. Without the encryption key, connections that need a key are refused with a plain
  message, and keyless local models still work. Owners create, edit, check and remove
  connections; members see them and can try them. At most one is the default (partial unique
  index).
- **Server-side request forgery guard.** Every save and every call checks the destination:
  - http or https only, with no credentials in the URL;
  - link-local and metadata addresses are always refused;
  - private and loopback addresses are allowed only when `ALLOW_PRIVATE_PROVIDER_URLS` is set,
    which is the default when `ENVIRONMENT=local`, for Ollama;
  - plain http only to private addresses.
- **Routing: native first.** The engine answers every message it can (skills, knowledge,
  techniques, runs). Only when it falls back (intent `unknown`) and the workspace has an enabled
  default connection does the conversation service ask the model. It sends a system prompt
  that says the model is external and can't see FORGE data, plus the last 10 turns. The reply
  is stored with intent `model.answer` and labelled in the UI with "Answered by <connection>
  (<model>), an external model". If the model fails, FORGE gives its own fallback and says the
  model failed. The model never triggers tools or writes. The agent runtime stays
  deterministic (ADR 0018).
- **Usage log.** `core_model_usage` (RLS) records one row per call: connection, user, provider,
  model, purpose (assistant, try), tokens, latency, ok or error kind. Prompts are not stored.
  `GET /providers/usage` sums the last 30 days.

## Consequences

- PRD criterion 5 is met with real adapters, tested against faked HTTP and, end to end, a fake
  OpenAI-compatible server in Playwright.
- Keys are only as safe as the encryption key; losing it means re-entering keys.
- DNS can change between the check and the request (rebinding). Making the check right
  before each request narrows the window but doesn't close it (technical debt).
- No streaming, no per-user keys, no cost estimates yet.
