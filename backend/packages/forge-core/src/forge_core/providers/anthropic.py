"""Adapter for Anthropic's Messages API (Claude)."""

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

API_VERSION = "2023-06-01"
_STOP = {"end_turn": "end", "stop_sequence": "end", "max_tokens": "max_tokens"}


class AnthropicProvider:
    def __init__(
        self,
        api_key: str,
        *,
        base_url: str = "https://api.anthropic.com",
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self._key = api_key
        self._base = base_url.rstrip("/")
        self._client = client or httpx.AsyncClient(timeout=DEFAULT_TIMEOUT)

    @property
    def name(self) -> str:
        return "anthropic"

    def _headers(self) -> dict[str, str]:
        return {
            "x-api-key": self._key,
            "anthropic-version": API_VERSION,
            "content-type": "application/json",
        }

    async def check_connection(self) -> None:
        await self.list_models()

    async def list_models(self) -> Sequence[ModelInfo]:
        body = await request_json(
            self._client,
            self.name,
            "GET",
            f"{self._base}/v1/models?limit=1000",
            headers=self._headers(),
        )
        data = body.get("data") if isinstance(body, dict) else None
        if not isinstance(data, list):
            raise ProviderError(self.name, "The model list wasn't in the expected format.")
        return [
            ModelInfo(id=str(m["id"]), display_name=m.get("display_name"))
            for m in data
            if isinstance(m, dict) and m.get("id")
        ]

    async def complete(self, request: CompletionRequest) -> CompletionResult:
        system = "\n\n".join(m.content for m in request.messages if m.role == "system")
        payload: dict[str, Any] = {
            "model": request.model,
            "max_tokens": request.max_tokens,
            "messages": [
                {"role": m.role, "content": m.content}
                for m in request.messages
                if m.role != "system"
            ],
        }
        if system:
            payload["system"] = system
        if request.temperature is not None:
            payload["temperature"] = request.temperature
        body = await request_json(
            self._client,
            self.name,
            "POST",
            f"{self._base}/v1/messages",
            headers=self._headers(),
            json=payload,
        )
        try:
            blocks = body["content"]
            text = "".join(b.get("text", "") for b in blocks if b.get("type") == "text")
        except (KeyError, TypeError, AttributeError):
            raise ProviderError(self.name, "The answer wasn't in the expected format.") from None
        usage = body.get("usage") or {}
        return CompletionResult(
            text=text,
            provider=self.name,
            model=str(body.get("model") or request.model),
            usage=Usage(int(usage.get("input_tokens") or 0), int(usage.get("output_tokens") or 0)),
            stop_reason=_STOP.get(str(body.get("stop_reason")), "other"),  # type: ignore[arg-type]
        )

    async def aclose(self) -> None:
        await self._client.aclose()
