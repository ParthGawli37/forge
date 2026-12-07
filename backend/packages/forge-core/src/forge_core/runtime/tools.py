"""Tools: the actions a run can take, each with an ``effect`` that the autonomy policy reads
(``policy.py``, ADR 0033): ``read`` changes nothing; ``write_reversible`` creates or changes
something a person can undo (drafts); ``write_final`` is hard to undo (closing, deleting,
sending); ``external`` reaches outside FORGE (a model, a website, a local agent)."""

import uuid
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol, runtime_checkable

type Effect = Literal["read", "write_reversible", "write_final", "external"]
EFFECTS: tuple[Effect, ...] = ("read", "write_reversible", "write_final", "external")


@dataclass(frozen=True, slots=True)
class ToolEnv:
    """What a tool may use: the run's workspace and requester, and host-provided services
    (e.g. a workspace-scoped reader or writer). Tools never see a raw database session."""

    workspace_id: uuid.UUID
    user_id: uuid.UUID
    services: Mapping[str, object] = field(default_factory=dict)

    def service(self, name: str) -> object:
        try:
            return self.services[name]
        except KeyError:
            raise LookupError(f"The host did not provide the {name!r} service") from None


@dataclass(frozen=True, slots=True)
class ToolOutput:
    summary: str  # one line a person can read in the run log
    data: Mapping[str, Any] = field(default_factory=dict)  # JSON-serialisable, for later steps


@runtime_checkable
class Tool(Protocol):
    @property
    def name(self) -> str: ...
    @property
    def description(self) -> str: ...
    @property
    def effect(self) -> Effect: ...

    async def run(self, env: ToolEnv, args: Mapping[str, Any]) -> ToolOutput: ...
