# ADR 0003: Provider-neutral ModelProvider contract inside FORGE CORE

- Status: Accepted
- Date: 2026-12-05

## Context

The SAD (section 4) requires every external model provider to implement a common adapter
contract covering configuration, authentication, model discovery, request formatting,
response normalisation, error handling and usage tracking. Native FORGE intelligence must keep
working when providers are unavailable. The PRD lists Anthropic, OpenAI, Gemini, NVIDIA NIM,
Groq, OpenRouter and Ollama.

## Decision

1. `forge_core.providers` defines a `typing.Protocol` named `ModelProvider` with
   `name`, `check_connection()`, `list_models()` and `complete(request)`.
2. Requests and results are frozen dataclasses with no vendor fields. `CompletionResult`
   carries `provider`, `model` and `Usage` so usage can be recorded per call.
3. Adapters raise only `ProviderError` subclasses: `ProviderUnavailableError`,
   `ProviderAuthError`, `ProviderRateLimitError`. Callers fall back to the native engine on
   `ProviderError`.
4. The contract has no third-party dependencies. An import-linter contract forbids web
   frameworks (FastAPI, Starlette, uvicorn) and app settings inside `forge_core`. SQLAlchemy is
   allowed in the package because FORGE CORE owns tables (MVP-002), but not in this module.
5. `forge_core.testing.FakeProvider` gives every product an offline provider for tests.
6. Credential storage (encrypted BYOK keys) belongs to the application, not FORGE CORE: the
   app decrypts a key and passes it to an adapter's constructor.

## Consequences

- Several PRD providers (OpenAI, Groq, OpenRouter, NVIDIA NIM, and Ollama's compatible
  endpoint) share the OpenAI-compatible API, so one adapter covers most of them. Anthropic and
  Gemini get their own adapters (M14).
- Streaming and tool calling are not in the contract yet. They will be added as optional
  methods when the agent runtime needs them, without breaking existing adapters.
- FORGE CORE stays installable in any Python project, which keeps the ULTRON path open.

## Alternatives considered

- **A third-party abstraction (for example LiteLLM)**: fast to start, but a large dependency
  in the core and less control over error normalisation. It could still be used inside one
  adapter later.
- **Abstract base classes**: work, but force inheritance; protocols let adapters stay plain classes.
