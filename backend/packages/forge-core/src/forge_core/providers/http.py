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


def _secrets(headers: Mapping[str, str]) -> list[str]:
    """Credentials sent in this request, so an error that echoes one can be scrubbed."""
    found = []
    for name, value in headers.items():
        if name.lower() in ("authorization", "x-api-key", "api-key"):
            secret = value.removeprefix("Bearer ").strip()
            if len(secret) >= 4:
                found.append(secret)
    return found


def _scrub(value: Any, secrets: list[str]) -> Any:
    """Replace credentials inside every string of a parsed error, before it is turned into text
    (``str()`` of a dict escapes backslashes, which would hide a key from a plain replace)."""
    if isinstance(value, str):
        for secret in secrets:
            value = value.replace(secret, "[key]")
        return value
    if isinstance(value, dict):
        return {k: _scrub(v, secrets) for k, v in value.items()}
    if isinstance(value, list):
        return [_scrub(v, secrets) for v in value]
    return value


def _message(response: httpx.Response, secrets: list[str]) -> str:
    """The provider's error text with any sent credential replaced, then shortened (scrubbing
    first, so a cut can't leave part of a key behind)."""
    try:
        body = response.json()
    except ValueError:
        text = response.text or response.reason_phrase
    else:
        body = _scrub(body, secrets)
        error = body.get("error") if isinstance(body, dict) else None
        if isinstance(error, dict):
            text = str(error.get("message") or error)
        elif isinstance(error, str):
            text = error
        else:
            text = str(body)
    for secret in secrets:
        text = text.replace(secret, "[key]")
    return text[:MAX_ERROR_TEXT]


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
    secrets = _secrets(headers)
    if status in (401, 403):
        raise ProviderAuthError(provider, f"The key was refused: {_message(response, secrets)}")
    if status == 429:
        retry = response.headers.get("retry-after")
        seconds = float(retry) if retry and retry.replace(".", "", 1).isdigit() else None
        raise ProviderRateLimitError(
            provider, f"Rate limited: {_message(response, secrets)}", seconds
        )
    if status >= 500:
        raise ProviderUnavailableError(
            provider, f"Provider error {status}: {_message(response, secrets)}"
        )
    if status >= 300:
        raise ProviderError(provider, f"Request refused ({status}): {_message(response, secrets)}")
    try:
        return response.json()
    except ValueError:
        raise ProviderError(provider, "The provider sent a response that isn't JSON.") from None
