"""Model-provider abstraction: the contract here, adapters (openai_compat, anthropic) later."""

from forge_core.providers.contract import (
    CompletionRequest,
    CompletionResult,
    Message,
    ModelInfo,
    ModelProvider,
    ProviderAuthError,
    ProviderError,
    ProviderRateLimitError,
    ProviderUnavailableError,
    Role,
    Usage,
)

__all__ = [
    "CompletionRequest",
    "CompletionResult",
    "Message",
    "ModelInfo",
    "ModelProvider",
    "ProviderAuthError",
    "ProviderError",
    "ProviderRateLimitError",
    "ProviderUnavailableError",
    "Role",
    "Usage",
]
