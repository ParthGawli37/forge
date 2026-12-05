import dataclasses

import pytest

from forge_core.providers import (
    CompletionRequest,
    Message,
    ModelProvider,
    ProviderAuthError,
    ProviderError,
    ProviderRateLimitError,
    ProviderUnavailableError,
    Usage,
)
from forge_core.testing import FakeProvider

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


def _request(text: str = "hello there") -> CompletionRequest:
    return CompletionRequest(model="fake-small", messages=[Message("user", text)])


def test_fake_provider_satisfies_the_protocol() -> None:
    # Static check (mypy verifies this assignment) and runtime check.
    provider: ModelProvider = FakeProvider()
    assert isinstance(provider, ModelProvider)


async def test_fake_provider_echoes_and_records_requests() -> None:
    provider = FakeProvider()

    result = await provider.complete(_request("hello there"))

    assert result.text == "hello there"
    assert result.provider == "fake"
    assert result.usage == Usage(input_tokens=2, output_tokens=2)
    assert provider.requests == [_request("hello there")]


async def test_fake_provider_returns_scripted_replies_in_order() -> None:
    provider = FakeProvider(replies=["first", "second"])

    assert (await provider.complete(_request())).text == "first"
    assert (await provider.complete(_request())).text == "second"


async def test_fake_provider_raises_the_configured_error() -> None:
    provider = FakeProvider(fail_with=ProviderUnavailableError("fake", "timed out"))

    with pytest.raises(ProviderError, match="fake: timed out"):
        await provider.complete(_request())
    with pytest.raises(ProviderUnavailableError):
        await provider.check_connection()


def test_every_provider_error_can_be_caught_as_provider_error() -> None:
    errors = [
        ProviderUnavailableError("p", "down"),
        ProviderAuthError("p", "bad key"),
        ProviderRateLimitError("p", "slow down", retry_after_seconds=3.0),
    ]
    assert all(isinstance(err, ProviderError) for err in errors)


def test_request_rejects_empty_messages_and_bad_limits() -> None:
    with pytest.raises(ValueError, match="at least one message"):
        CompletionRequest(model="m", messages=[])
    with pytest.raises(ValueError, match="max_tokens"):
        CompletionRequest(model="m", messages=[Message("user", "hi")], max_tokens=0)


def test_types_are_immutable() -> None:
    message = Message("user", "hi")
    with pytest.raises(dataclasses.FrozenInstanceError):
        message.content = "changed"  # type: ignore[misc]


def test_usage_totals_tokens() -> None:
    assert Usage(input_tokens=3, output_tokens=4).total_tokens == 7
