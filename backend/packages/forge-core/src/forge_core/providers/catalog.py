"""The providers FORGE knows how to reach, with their default endpoints.

Most speak the OpenAI chat-completions protocol, so one adapter covers them; Anthropic has its
own. "custom" is any OpenAI-compatible server (LM Studio, vLLM, LiteLLM, a company gateway).
Endpoints were checked against each provider's documentation on 5 Dec 2026.
"""

from dataclasses import dataclass
from typing import Literal

from forge_core.errors import InvalidError

WireProtocol = Literal["openai", "anthropic"]


@dataclass(frozen=True)
class ProviderKind:
    id: str
    label: str
    protocol: WireProtocol
    base_url: str
    needs_key: bool = True
    base_url_editable: bool = False
    example_model: str = ""
    local: bool = False


KINDS: dict[str, ProviderKind] = {
    k.id: k
    for k in (
        ProviderKind("anthropic", "Anthropic (Claude)", "anthropic", "https://api.anthropic.com",
                     example_model="claude-sonnet-5-5"),
        ProviderKind("openai", "OpenAI", "openai", "https://api.openai.com/v1",
                     example_model="gpt-5-mini"),
        ProviderKind("gemini", "Google Gemini", "openai",
                     "https://generativelanguage.googleapis.com/v1beta/openai",
                     example_model="gemini-2.5-flash"),
        ProviderKind("groq", "Groq", "openai", "https://api.groq.com/openai/v1",
                     example_model="llama-3.3-70b-versatile"),
        ProviderKind("openrouter", "OpenRouter", "openai", "https://openrouter.ai/api/v1",
                     example_model="openrouter/auto"),
        ProviderKind("nvidia", "NVIDIA NIM", "openai", "https://integrate.api.nvidia.com/v1",
                     example_model="meta/llama-3.3-70b-instruct"),
        ProviderKind("ollama", "Ollama (on your computer)", "openai",
                     "http://localhost:11434/v1", needs_key=False, base_url_editable=True,
                     example_model="llama3.2", local=True),
        ProviderKind("custom", "Other OpenAI-compatible server", "openai", "",
                     needs_key=False, base_url_editable=True),
    )
}  # fmt: skip


def kind(kind_id: str) -> ProviderKind:
    try:
        return KINDS[kind_id]
    except KeyError:
        raise InvalidError(f"Unknown provider {kind_id!r}.") from None
