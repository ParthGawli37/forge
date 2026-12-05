# Learning notes

One section per milestone: what was built, why, how it works, key concepts, how it is
tested, what commonly goes wrong, exercises, and interview questions.

---

## M1: Repository, tooling and CI

**What.** A monorepo with a Python uv workspace (`forge-app`, `forge-core`), a Vite React
frontend, Docker Compose Postgres, pre-commit hooks and GitHub Actions CI.

**Why.** One repository keeps API and UI changes in one PR. A separate `forge-core` package
makes "FORGE CORE is independent" something a tool checks, not a promise.

**How.** `backend/pyproject.toml` is both the workspace root and the app package;
`[tool.uv.sources] forge-core = { workspace = true }` installs the core package in editable
mode. `uv.lock` pins every version; CI runs `uv sync --locked` so a stale lockfile fails.
import-linter reads `backend/.importlinter` and fails if a forbidden import exists anywhere in
the import graph, including indirect ones.

**Concepts.** Lockfiles and reproducible builds; editable installs; static import analysis;
CI service containers; LF line endings via `.gitattributes`.

**Testing.** Smoke tests that both packages import; a deliberate forbidden import proved the
boundary check fails.

**Common failures.** Forgetting to commit the lockfile; CRLF line endings from Windows editors
breaking shell scripts; running `uv run` outside `backend/` so the project is not found.

**Exercises.**
1. Add `import forge_app` to a file in `forge_core` and run `uv run lint-imports`. Read the output, then revert.
2. Change a dependency version in `pyproject.toml` without running `uv lock` and see `uv sync --locked` fail.

**Interview questions.**
- Why a modular monolith rather than microservices for an early-stage product?
- How would you enforce architectural boundaries in a Python codebase?
- What does a lockfile guarantee, and what does it not?

---

## M2: Backend core

**What.** FastAPI app factory, pydantic-settings, async SQLAlchemy engine and sessions,
Alembic migrations, a single error shape, request ids with JSON logs, and a health check.

**Why.** These patterns are copied by every later feature, so they are fixed first. Async
suits later LLM streaming and agent status updates (ADR 0002).

**How.** `create_app(settings)` builds the app; its lifespan creates one engine (connection
pool) and disposes it at shutdown. `get_session` yields one `AsyncSession` per request;
services commit explicitly and anything else rolls back. Exception handlers turn every error
into `{"error": {"code", "message"}}`. A pure ASGI middleware sets a request id in a
`ContextVar`, which the JSON log formatter reads, so every line from one request shares an id.

**Concepts.** App factory pattern; dependency injection in FastAPI; connection pooling;
ASGI middleware vs `BaseHTTPMiddleware`; `ContextVar` for per-request state in async code;
migration naming conventions; `alembic check` for drift.

**Testing.** Unit tests build the app without its lifespan (no database). Integration tests
run the lifespan against real Postgres. The 503 path is tested with an unreachable port.

**Common failures.** Forgetting `await` (mypy strict catches most); lazy-loading a
relationship in async code (raises `MissingGreenlet`); autogenerate missing a model because it
was not imported in `forge_app/models.py`; leaking exception text in 500 responses.

**Exercises.**
1. Add a route that raises `ConflictError` and check the response shape.
2. Stop Postgres and call `/api/v1/health`. Find the warning in the logs by request id.

**Interview questions.**
- Why use an app factory instead of a module-level `app`?
- How do you correlate logs for one request in an async web service?
- What does `expire_on_commit=False` change, and why does it matter in async SQLAlchemy?
- How do you make database migrations safe in CI?

---

## M3: FORGE CORE provider contract and boundaries

**What.** `forge_core.providers` defines the provider-neutral types (`Message`,
`CompletionRequest`, `CompletionResult`, `Usage`, `ModelInfo`), an error hierarchy, and the
`ModelProvider` protocol. `forge_core.testing.FakeProvider` is an offline test double. The code
is now three top-level packages, `forge_app` → `testforge` → `forge_core`, held in that order by
an import-linter *layers* contract, with web frameworks kept out of the lower two. The shared
SQLAlchemy `Base` moved into `forge_core.db`, because FORGE CORE owns tables of its own.

**Why.** Every external model (Anthropic, OpenAI-compatible, Gemini, Ollama, ...) must fit one
contract so FORGE CORE never depends on a vendor, and the native engine can take over when a
provider fails (SAD section 4). See ADR 0003.

**How.** `ModelProvider` is a `typing.Protocol`: any class with the right methods satisfies it,
with no inheritance. mypy checks it statically; `@runtime_checkable` allows `isinstance` for
method presence. Adapters raise only `ProviderError` subclasses, so callers have one thing to
catch: `ProviderAuthError` means the user must fix their key, `ProviderUnavailableError` means
try later or fall back.

**Concepts.** Structural typing (protocols) vs nominal typing (abstract base classes); the
adapter pattern; frozen dataclasses for immutable value objects; test doubles (fakes vs mocks);
layered architecture and why a domain package should not know about HTTP.

**Testing.** Unit tests for the fake provider's behaviour, the error hierarchy, request
validation and immutability. A draft PR with a deliberate forbidden import showed CI failing.

**Common failures.** `isinstance` with a runtime-checkable protocol only checks that methods
exist, not their signatures; leaking vendor-specific fields into shared types; catching bare
`Exception` around provider calls and hiding bugs.

**Exercises.**
1. Write a `ReversingProvider` that returns the last message reversed and type it as `ModelProvider`.
2. Remove `complete` from `FakeProvider` and see what mypy and the runtime check each report.
3. Add `import fastapi` inside `src/testforge/__init__.py`, run `uv run lint-imports`, read which contract breaks, revert.

**Interview questions.**
- Protocol or abstract base class: when would you choose each?
- How would you design a fallback when an LLM provider is down or rate limited?
- Why should provider errors be normalised into your own exception types?
- What is the difference between a *forbidden* and a *layers* import contract?
