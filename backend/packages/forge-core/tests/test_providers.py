"""Provider adapters against a fake HTTP transport, the secret box and the network guard."""

import ipaddress
import json

import httpx
import pytest

from forge_core.errors import InvalidError
from forge_core.providers import (
    CompletionRequest,
    Message,
    ProviderAuthError,
    ProviderError,
    ProviderRateLimitError,
    ProviderUnavailableError,
)
from forge_core.providers.anthropic import API_VERSION, AnthropicProvider
from forge_core.providers.network import check_destination, normalise_base_url
from forge_core.providers.openai_compat import OpenAICompatibleProvider
from forge_core.secrets import SecretBox, SecretsError, generate_key, hint

pytestmark = pytest.mark.anyio
REQUEST = CompletionRequest(
    model="m1", messages=[Message("system", "Be brief."), Message("user", "Hi")], max_tokens=50
)


def client(handler):  # type: ignore[no-untyped-def]
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


async def test_openai_compatible_completion_and_models() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.url.path.endswith("/models"):
            return httpx.Response(200, json={"data": [{"id": "b"}, {"id": "a"}]})
        return httpx.Response(
            200,
            json={
                "model": "m1-2026",
                "choices": [{"message": {"content": "Hello"}, "finish_reason": "length"}],
                "usage": {"prompt_tokens": 7, "completion_tokens": 2},
            },
        )

    provider = OpenAICompatibleProvider(
        "openai", "https://api.example/v1/", "sk-secret", client=client(handler),
        new_token_param=True,
    )  # fmt: skip
    assert [m.id for m in await provider.list_models()] == ["a", "b"]
    result = await provider.complete(REQUEST)
    assert (result.text, result.model, result.stop_reason) == ("Hello", "m1-2026", "max_tokens")
    assert result.usage.total_tokens == 9
    post = seen[-1]
    assert str(post.url) == "https://api.example/v1/chat/completions"
    assert post.headers["authorization"] == "Bearer sk-secret"
    body = json.loads(post.content)
    assert body["max_completion_tokens"] == 50 and "max_tokens" not in body
    assert body["messages"][0] == {"role": "system", "content": "Be brief."}


async def test_ollama_style_server_without_a_key() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert "authorization" not in request.headers
        body = json.loads(request.content)
        assert body["max_tokens"] == 50
        return httpx.Response(200, json={"choices": [{"message": {"content": "ok"}}]})

    provider = OpenAICompatibleProvider("ollama", "http://localhost:11434/v1", None,
                                        client=client(handler))  # fmt: skip
    result = await provider.complete(REQUEST)
    assert result.text == "ok" and result.usage.total_tokens == 0 and result.model == "m1"


async def test_anthropic_messages() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["x-api-key"] == "ak"
        assert request.headers["anthropic-version"] == API_VERSION
        if request.url.path == "/v1/models":
            return httpx.Response(200, json={"data": [{"id": "claude-x", "display_name": "X"}]})
        body = json.loads(request.content)
        assert body["system"] == "Be brief."
        assert body["messages"] == [{"role": "user", "content": "Hi"}]
        return httpx.Response(
            200,
            json={
                "model": "claude-x",
                "content": [{"type": "text", "text": "Hi "}, {"type": "text", "text": "there"}],
                "usage": {"input_tokens": 5, "output_tokens": 2},
                "stop_reason": "end_turn",
            },
        )

    provider = AnthropicProvider("ak", client=client(handler))
    assert (await provider.list_models())[0].display_name == "X"
    result = await provider.complete(REQUEST)
    assert (result.text, result.stop_reason, result.usage.input_tokens) == ("Hi there", "end", 5)


@pytest.mark.parametrize(
    ("status", "error", "headers"),
    [
        (401, ProviderAuthError, {}),
        (403, ProviderAuthError, {}),
        (429, ProviderRateLimitError, {"retry-after": "3"}),
        (503, ProviderUnavailableError, {}),
        (400, ProviderError, {}),
    ],
)
async def test_http_failures_map_to_provider_errors(
    status: int, error: type[ProviderError], headers: dict[str, str]
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(status, json={"error": {"message": "nope"}}, headers=headers)

    provider = OpenAICompatibleProvider("groq", "https://x/v1", "sk-top-secret",
                                        client=client(handler))  # fmt: skip
    with pytest.raises(error) as caught:
        await provider.complete(REQUEST)
    assert "nope" in str(caught.value) and "sk-top-secret" not in str(caught.value)
    if isinstance(caught.value, ProviderRateLimitError):
        assert caught.value.retry_after_seconds == 3


async def test_network_failure_and_malformed_answers() -> None:
    def down(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused")

    with pytest.raises(ProviderUnavailableError, match="Couldn't reach"):
        await OpenAICompatibleProvider("x", "https://x", None, client=client(down)).complete(
            REQUEST
        )

    def odd(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"choices": []})

    with pytest.raises(ProviderError, match="expected format"):
        await OpenAICompatibleProvider("x", "https://x", None, client=client(odd)).complete(REQUEST)


def test_secret_box_round_trip_binding_and_rotation() -> None:
    old, new = generate_key(), generate_key()
    box = SecretBox.from_config(old)
    assert box is not None
    sealed = box.encrypt("sk-123456789", context="ws-1")
    assert "sk-123456789" not in sealed
    assert box.decrypt(sealed, context="ws-1") == "sk-123456789"
    with pytest.raises(SecretsError):
        box.decrypt(sealed, context="ws-2")  # copied into another workspace
    rotated = SecretBox.from_config(f"{new},{old}")
    assert rotated is not None
    assert rotated.decrypt(sealed, context="ws-1") == "sk-123456789"
    assert rotated.needs_rotation(sealed)
    only_new = SecretBox.from_config(new)
    assert only_new is not None
    with pytest.raises(SecretsError, match="isn't configured"):
        only_new.decrypt(sealed, context="ws-1")
    assert SecretBox.from_config("") is None
    with pytest.raises(SecretsError, match="32 bytes"):
        SecretBox.from_config("c2hvcnQ=")
    assert hint("sk-abcdefgh1234") == "…1234" and hint("short") == "…"


async def test_network_guard() -> None:
    assert normalise_base_url(" https://api.x.com/v1/ ") == "https://api.x.com/v1"
    for bad in ("ftp://x", "https://user:pw@x.com", "https://x.com/?a=1", "localhost:11434"):
        with pytest.raises(InvalidError):
            normalise_base_url(bad)
    with pytest.raises(InvalidError, match="not allowed"):
        await check_destination("http://169.254.169.254/latest", allow_private=True)
    with pytest.raises(InvalidError, match="Private"):
        await check_destination("http://127.0.0.1:11434/v1", allow_private=False)
    with pytest.raises(InvalidError, match="Private"):
        await check_destination("https://10.1.2.3/v1", allow_private=False)
    assert await check_destination("http://127.0.0.1:11434/v1", allow_private=True)
    with pytest.raises(InvalidError, match="https"):
        await check_destination("http://8.8.8.8/v1", allow_private=True)
    assert await check_destination("https://8.8.8.8/v1", allow_private=False)


@pytest.mark.parametrize(
    "url",
    [
        "https://100.100.100.200/latest",  # shared address space: a cloud metadata service
        "https://100.64.0.1/v1",  # carrier NAT and Tailscale
        "https://[fd00::1]/v1",  # unique-local IPv6
        "https://[::ffff:10.0.0.5]/v1",  # IPv4-mapped private address
        "https://192.0.2.10/v1",  # documentation range, never on the internet
    ],
)
async def test_non_global_addresses_need_the_private_switch(url: str) -> None:
    with pytest.raises(InvalidError, match="Private"):
        await check_destination(url, allow_private=False)
    assert await check_destination(url, allow_private=True)


@pytest.mark.parametrize(
    "url", ["http://[::ffff:169.254.169.254]/latest", "http://[64:ff9b::a9fe:a9fe]/latest"]
)
async def test_metadata_address_in_ipv6_clothing_is_refused(url: str) -> None:
    with pytest.raises(InvalidError, match="not allowed"):
        await check_destination(url, allow_private=True)


async def test_a_name_resolving_to_a_non_global_address_is_checked_like_the_address() -> None:
    async def resolver(host: str) -> list[ipaddress.IPv4Address | ipaddress.IPv6Address]:
        return [ipaddress.ip_address("100.100.100.200")]

    with pytest.raises(InvalidError, match="Private"):
        await check_destination("https://evil.example/v1", allow_private=False, resolver=resolver)
