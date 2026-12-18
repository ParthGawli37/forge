"""The registry of capabilities and the one way to call them."""

from collections.abc import Awaitable, Callable, Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

from forge_core.capabilities.policy import Grant, decide
from forge_core.capabilities.schema import validate_args
from forge_core.errors import DomainError, ForbiddenError, NotFoundError
from forge_core.runtime.tools import EFFECTS, Effect, ToolEnv

type Handler = Callable[[ToolEnv, dict[str, Any]], Awaitable[Mapping[str, Any]]]


@dataclass(frozen=True, slots=True)
class Capability:
    name: str  # snake_case, stable: clients call it by this name
    title: str
    description: str  # what it does and returns, written for an LLM choosing a tool
    effect: Effect
    handler: Handler
    input_schema: Mapping[str, Any] = field(
        default_factory=lambda: {"type": "object", "properties": {}}
    )

    def __post_init__(self) -> None:
        if self.effect not in EFFECTS:
            raise ValueError(f"unknown effect {self.effect!r}")
        if not self.name.replace("_", "").isalnum() or self.name != self.name.lower():
            raise ValueError(f"capability names are snake_case: {self.name!r}")


class CapabilityDenied(ForbiddenError):
    code = "capability_denied"


class NeedsApproval(DomainError):
    """The policy says a person must approve this call first."""

    code = "needs_approval"


class CapabilityRegistry:
    def __init__(self, capabilities: Iterable[Capability] = ()) -> None:
        self._items: dict[str, Capability] = {}
        for capability in capabilities:
            self.register(capability)

    def register(self, capability: Capability) -> None:
        if capability.name in self._items:
            raise ValueError(f"capability {capability.name!r} is registered twice")
        self._items[capability.name] = capability

    def get(self, name: str) -> Capability:
        try:
            return self._items[name]
        except KeyError:
            raise NotFoundError(f"There is no capability called {name!r}.") from None

    def all(self) -> list[Capability]:
        return sorted(self._items.values(), key=lambda c: c.name)


async def invoke(
    capability: Capability, env: ToolEnv, args: Mapping[str, Any] | None, grant: Grant | None
) -> Mapping[str, Any]:
    """Check the policy, then the arguments, then run. ``deny`` and ``ask`` never run."""
    decision = decide(capability.effect, grant)
    if decision == "deny":
        raise CapabilityDenied(f"This actor may not use {capability.name}.")
    if decision == "ask":
        raise NeedsApproval(f"{capability.name} needs a person's approval first.")
    return await capability.handler(env, validate_args(capability.input_schema, args))
