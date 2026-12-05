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
    method: str = "rule"  # rule | slot_fill | fallback (M10 adds naive_bayes)
    evidence: str = ""


@dataclass(frozen=True, slots=True)
class SetPreference:
    key: str
    value: str


@dataclass(frozen=True, slots=True)
class DeletePreference:
    key: str | None  # None deletes every preference of the user


type Effect = SetPreference | DeletePreference


@dataclass(frozen=True, slots=True)
class TurnContext:
    """Everything a skill may read. Skills never touch the database: they return effects."""

    workspace_id: uuid.UUID
    user_id: uuid.UUID
    user_name: str
    preferences: Mapping[str, str]
    state: DialogueState
    skills: Sequence["Skill"]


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

    def prompt_for(self, slot: str) -> str: ...

    def run(self, ctx: TurnContext, slots: Mapping[str, str]) -> SkillResult: ...


@runtime_checkable
class Pack(Protocol):
    """A product's bundle of skills (TESTFORGE is one). FORGE CORE never imports a pack."""

    @property
    def name(self) -> str: ...
    @property
    def skills(self) -> Sequence[Skill]: ...
