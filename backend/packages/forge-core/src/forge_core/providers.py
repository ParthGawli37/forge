"""The contract every model provider implements.

FORGE CORE talks to models only through ``ModelProvider``. Each provider (Anthropic,
OpenAI-compatible, Ollama, ...) is an adapter that turns these provider-neutral types into
its own API calls and back. Nothing above this layer knows which provider answered.

Adapters live outside this module and arrive in a later milestone. This module has no
third-party dependencies on purpose.
"""

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Literal, Protocol, runtime_checkable

Role = Literal["system", "user", "assistant"]


@dataclass(frozen=True, slots=True)
class Message:
    role: Role
    content: str


@dataclass(frozen=True, slots=True)
class CompletionRequest:
    model: str
    messages: Sequence[Message]
    max_tokens: int = 1024
    temperature: float | None = None

    def __post_init__(self) -> None:
        if not self.messages:
            raise ValueError("a completion request needs at least one message")
        if self.max_tokens < 1:
            raise ValueError("max_tokens must be at least 1")


@dataclass(frozen=True, slots=True)
class Usage:
    input_tokens: int
    output_tokens: int

    @property
    def total_tokens(self) -> int:
        return self.input_tokens + self.output_tokens


@dataclass(frozen=True, slots=True)
class CompletionResult:
    """A provider's answer, normalised. ``provider`` and ``model`` say who actually answered."""

    text: str
    provider: str
    model: str
    usage: Usage
    stop_reason: Literal["end", "max_tokens", "other"] = "end"


@dataclass(frozen=True, slots=True)
class ModelInfo:
    id: str
    display_name: str | None = None
    context_window: int | None = None
    capabilities: frozenset[str] = field(default_factory=frozenset)


class ProviderError(Exception):
    """Base class: callers catch this to fall back (for example to native FORGE)."""

    def __init__(self, provider: str, message: str) -> None:
        super().__init__(f"{provider}: {message}")
        self.provider = provider


class ProviderUnavailableError(ProviderError):
    """Network failure, timeout or provider outage. Retrying later may succeed."""


class ProviderAuthError(ProviderError):
    """The key is missing, wrong or revoked. Retrying will not help; the user must act."""


class ProviderRateLimitError(ProviderError):
    """The provider throttled the request."""

    def __init__(self, provider: str, message: str, retry_after_seconds: float | None) -> None:
        super().__init__(provider, message)
        self.retry_after_seconds = retry_after_seconds


@runtime_checkable
class ModelProvider(Protocol):
    """What every adapter provides. Implementations raise only ``ProviderError`` subclasses."""

    @property
    def name(self) -> str:
        """Stable identifier, e.g. "anthropic" or "ollama"."""
        ...

    async def check_connection(self) -> None:
        """Verify credentials and reachability. Raises a ``ProviderError`` if not usable."""
        ...

    async def list_models(self) -> Sequence[ModelInfo]:
        """Models this provider offers to this user. May be a fixed list."""
        ...

    async def complete(self, request: CompletionRequest) -> CompletionResult:
        """Run one completion."""
        ...
