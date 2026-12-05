"""Test doubles for FORGE CORE contracts.

``FakeProvider`` is a deterministic, offline ModelProvider. Products use it in their tests
so no test ever needs a network connection or an API key.
"""

from collections.abc import Sequence

from forge_core.providers import (
    CompletionRequest,
    CompletionResult,
    ModelInfo,
    ProviderError,
    Usage,
)


class FakeProvider:
    """Replies with a scripted answer, or echoes the last message, and records every request."""

    def __init__(
        self,
        *,
        name: str = "fake",
        replies: Sequence[str] = (),
        fail_with: ProviderError | None = None,
    ) -> None:
        self._name = name
        self._replies = list(replies)
        self._fail_with = fail_with
        self.requests: list[CompletionRequest] = []

    @property
    def name(self) -> str:
        return self._name

    async def check_connection(self) -> None:
        if self._fail_with is not None:
            raise self._fail_with

    async def list_models(self) -> Sequence[ModelInfo]:
        return [ModelInfo(id="fake-small", display_name="Fake small model")]

    async def complete(self, request: CompletionRequest) -> CompletionResult:
        self.requests.append(request)
        if self._fail_with is not None:
            raise self._fail_with
        text = self._replies.pop(0) if self._replies else request.messages[-1].content
        input_tokens = sum(len(m.content.split()) for m in request.messages)
        return CompletionResult(
            text=text,
            provider=self._name,
            model=request.model,
            usage=Usage(input_tokens=input_tokens, output_tokens=len(text.split())),
        )
