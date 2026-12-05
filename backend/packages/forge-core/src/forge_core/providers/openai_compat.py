"""Adapter for the OpenAI chat-completions protocol: OpenAI, Gemini, Groq, OpenRouter,
NVIDIA NIM, Ollama and any compatible server."""

from collections.abc import Sequence
from typing import Any

import httpx

from forge_core.providers.contract import (
    CompletionRequest,
    CompletionResult,
    ModelInfo,
    ProviderError,
    Usage,
)
from forge_core.providers.http import DEFAULT_TIMEOUT, request_json

_STOP = {"stop": "end", "length": "max_tokens"}


class OpenAICompatibleProvider:
    def __init__(
        self,
        name: str,
        base_url: str,
        api_key: str | None,
        *,
        client: httpx.AsyncClient | None = None,
        new_token_param: bool = False,
    ) -> None:
        self._name = name
        self._base = base_url.rstrip("/")
        self._key = api_key
        self._client = client or httpx.AsyncClient(timeout=DEFAULT_TIMEOUT)
        # OpenAI's newer models take max_completion_tokens; most compatible servers max_tokens.
        self._token_param = "max_completion_tokens" if new_token_param else "max_tokens"

    @property
    def name(self) -> str:
        return self._name

    def _headers(self) -> dict[str, str]:
        headers = {"content-type": "application/json"}
        if self._key:
            headers["authorization"] = f"Bearer {self._key}"
        return headers

    async def check_connection(self) -> None:
        await self.list_models()

    async def list_models(self) -> Sequence[ModelInfo]:
        body = await request_json(
            self._client, self._name, "GET", f"{self._base}/models", headers=self._headers()
        )
        data = body.get("data") if isinstance(body, dict) else None
        if not isinstance(data, list):
            raise ProviderError(self._name, "The model list wasn't in the expected format.")
        ids = sorted({str(m["id"]) for m in data if isinstance(m, dict) and m.get("id")})
        return [ModelInfo(id=i) for i in ids]

    async def complete(self, request: CompletionRequest) -> CompletionResult:
        payload: dict[str, Any] = {
            "model": request.model,
            "messages": [{"role": m.role, "content": m.content} for m in request.messages],
            self._token_param: request.max_tokens,
        }
        if request.temperature is not None:
            payload["temperature"] = request.temperature
        body = await request_json(
            self._client,
            self._name,
            "POST",
            f"{self._base}/chat/completions",
            headers=self._headers(),
            json=payload,
        )
        try:
            choice = body["choices"][0]
            text = choice["message"].get("content") or ""
        except (KeyError, IndexError, TypeError, AttributeError):
            raise ProviderError(self._name, "The answer wasn't in the expected format.") from None
        usage = body.get("usage") or {}
        return CompletionResult(
            text=str(text),
            provider=self._name,
            model=str(body.get("model") or request.model),
            usage=Usage(
                int(usage.get("prompt_tokens") or 0), int(usage.get("completion_tokens") or 0)
            ),
            stop_reason=_STOP.get(str(choice.get("finish_reason")), "other"),  # type: ignore[arg-type]
        )

    async def aclose(self) -> None:
        await self._client.aclose()
