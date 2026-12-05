"""Frame-based dialogue state: what the conversation is in the middle of.

A *frame* is the intent being worked on plus the slots gathered so far. When a skill needs a
slot the user has not given, the engine asks for it and records ``pending_slot``; the next
message fills that slot instead of being classified from scratch. ``focus`` remembers the last
entity of each type mentioned (a project, a test case) so later turns can say "it".

The state is stored as JSON on the conversation row, so it survives restarts and has no
per-process memory.
"""

from dataclasses import asdict, dataclass, field, replace
from typing import Any

STATE_VERSION = 1


@dataclass(frozen=True, slots=True)
class DialogueState:
    active_intent: str | None = None
    slots: dict[str, str] = field(default_factory=dict)
    pending_slot: str | None = None
    focus: dict[str, dict[str, str]] = field(default_factory=dict)
    last_intent: str | None = None
    turns: int = 0

    @property
    def awaiting(self) -> bool:
        return self.active_intent is not None and self.pending_slot is not None

    def open_frame(self, intent: str, slots: dict[str, str], pending: str) -> "DialogueState":
        return replace(self, active_intent=intent, slots=dict(slots), pending_slot=pending)

    def close_frame(self, intent: str) -> "DialogueState":
        return replace(self, active_intent=None, slots={}, pending_slot=None, last_intent=intent)

    def with_focus(self, focus: dict[str, dict[str, str]]) -> "DialogueState":
        return replace(self, focus={**self.focus, **{k: dict(v) for k, v in focus.items()}})

    def next_turn(self) -> "DialogueState":
        return replace(self, turns=self.turns + 1)

    def to_json(self) -> dict[str, Any]:
        return {"v": STATE_VERSION, **asdict(self)}

    @classmethod
    def from_json(cls, data: dict[str, Any] | None) -> "DialogueState":
        """Unknown or older shapes start fresh rather than failing the conversation."""
        if not data or data.get("v") != STATE_VERSION:
            return cls()
        return cls(
            active_intent=data.get("active_intent"),
            slots={str(k): str(v) for k, v in (data.get("slots") or {}).items()},
            pending_slot=data.get("pending_slot"),
            focus={
                str(k): {str(a): str(b) for a, b in v.items()}
                for k, v in (data.get("focus") or {}).items()
            },
            last_intent=data.get("last_intent"),
            turns=int(data.get("turns") or 0),
        )
