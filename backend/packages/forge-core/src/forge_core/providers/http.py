"""Shared HTTP plumbing for adapters: one place maps HTTP failures to provider errors.

Error messages never include the request headers, so an API key can't leak into logs or UI.
"""

from collections.abc import Mapping
from typing import Any

import httpx

from forge_core.providers.contract import (
    ProviderAuthError,
    ProviderError,
    ProviderRateLimitError,
    ProviderUnavailableError,
)

DEFAULT_TIMEOUT = httpx.Timeout(60.0, connect=10.0)
MAX_ERROR_TEXT = 300


def _message(response: httpx.Response) -> str:
    try:
        body = response.json()
    except ValueError:
        return response.text[:MAX_ERROR_TEXT] or response.reason_phrase
    error = body.get("error") if isinstance(body, dict) else None
    if isinstance(error, dict):
        return str(error.get("message") or error)[:MAX_ERROR_TEXT]
    if isinstance(error, str):
        return error[:MAX_ERROR_TEXT]
    return str(body)[:MAX_ERROR_TEXT]


async def request_json(
    client: httpx.AsyncClient,
    provider: str,
    method: str,
    url: str,
    *,
    headers: Mapping[str, str],
    json: Mapping[str, Any] | None = None,
) -> Any:
    try:
        response = await client.request(method, url, headers=dict(headers), json=json)
    except httpx.TimeoutException:
        raise ProviderUnavailableError(provider, "The provider took too long to answer.") from None
    except httpx.HTTPError as exc:
        raise ProviderUnavailableError(
            provider, f"Couldn't reach the provider ({type(exc).__name__})."
        ) from None
    status = response.status_code
    if status in (401, 403):
        raise ProviderAuthError(provider, f"The key was refused: {_message(response)}")
    if status == 429:
        retry = response.headers.get("retry-after")
        seconds = float(retry) if retry and retry.replace(".", "", 1).isdigit() else None
        raise ProviderRateLimitError(provider, f"Rate limited: {_message(response)}", seconds)
    if status >= 500:
        raise ProviderUnavailableError(provider, f"Provider error {status}: {_message(response)}")
    if status >= 300:
        raise ProviderError(provider, f"Request refused ({status}): {_message(response)}")
    try:
        return response.json()
    except ValueError:
        raise ProviderError(provider, "The provider sent a response that isn't JSON.") from None
