"""Value types shared by the engine, skills and packs. Pure data: no I/O, no framework."""

import re
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Protocol, runtime_checkable

from forge_core.conversation.state import DialogueState


@dataclass(frozen=True, slots=True)
class Understanding:
    """What the engine concluded the user meant, with how sure it is and why."""

    intent: str
    confidence: float
    slots: Mapping[str, str] = field(default_factory=dict)
    method: str = "rule"  # rule | naive_bayes | slot_fill | clarify | fallback
    evidence: str = ""
    alternatives: Sequence[tuple[str, float]] = ()


@dataclass(frozen=True, slots=True)
class SetPreference:
    key: str
    value: str


@dataclass(frozen=True, slots=True)
class DeletePreference:
    key: str | None  # None deletes every preference of the user


@dataclass(frozen=True, slots=True)
class StartRun:
    """Ask the host to plan and start an agent run (it stops for approval before writing)."""

    task: str
    params: Mapping[str, object]


type Effect = SetPreference | DeletePreference | StartRun


@dataclass(frozen=True, slots=True)
class TurnEnv:
    """Per-request things the host provides: read-only services for packs and vocabularies
    (e.g. the workspace's project names) used to recognise entities."""

    services: Mapping[str, object] = field(default_factory=dict)
    vocabularies: Mapping[str, Sequence[str]] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class TurnContext:
    """Everything a skill may read. Skills never write: they return effects."""

    workspace_id: uuid.UUID
    user_id: uuid.UUID
    user_name: str
    preferences: Mapping[str, str]
    state: DialogueState
    skills: Sequence["Skill"]
    env: TurnEnv = field(default_factory=TurnEnv)

    def service(self, name: str) -> object:
        try:
            return self.env.services[name]
        except KeyError:
            raise LookupError(f"The host did not provide the {name!r} service") from None


@dataclass(frozen=True, slots=True)
class SkillResult:
    text: str
    effects: Sequence[Effect] = ()
    # A skill may ask for one more slot (e.g. a yes/no confirmation) instead of finishing.
    ask_slot: str | None = None
    focus: Mapping[str, Mapping[str, str]] = field(default_factory=dict)


@runtime_checkable
class Skill(Protocol):
    """One thing the engine can do. ``patterns`` are anchored regexes; named groups fill slots."""

    @property
    def intent(self) -> str: ...
    @property
    def description(self) -> str: ...
    @property
    def examples(self) -> Sequence[str]: ...
    @property
    def patterns(self) -> Sequence[re.Pattern[str]]: ...
    @property
    def required_slots(self) -> Sequence[str]: ...
    @property
    def training(self) -> Sequence[str]:
        """Example messages for the classifier; entities written as ``{type}``."""
        ...

    @property
    def vocabulary(self) -> Mapping[str, Sequence[str]]:
        """Fixed entity terms this skill needs recognised, e.g. {"status": ["draft", ...]}."""
        ...

    def prompt_for(self, slot: str) -> str: ...

    async def run(self, ctx: TurnContext, slots: Mapping[str, str]) -> SkillResult: ...


@runtime_checkable
class Pack(Protocol):
    """A product's bundle of skills (TESTFORGE is one). FORGE CORE never imports a pack."""

    @property
    def name(self) -> str: ...
    @property
    def skills(self) -> Sequence[Skill]: ...
