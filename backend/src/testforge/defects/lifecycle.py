"""The defect life cycle as a small state machine.

new -> open (accepted) -> in_progress -> fixed -> verified -> closed, with rejected and deferred
as triage outcomes and "reopen" from fixed, verified, closed, rejected or deferred back to open.
Drafts (proposed by an import or agent) become new when approved, or are rejected.
"""

from dataclasses import dataclass

from testforge.models import DefectStatus as S

TRANSITIONS: dict[S, tuple[S, ...]] = {
    S.DRAFT: (S.NEW, S.REJECTED),
    S.NEW: (S.OPEN, S.IN_PROGRESS, S.REJECTED, S.DEFERRED),
    S.OPEN: (S.IN_PROGRESS, S.FIXED, S.REJECTED, S.DEFERRED),
    S.IN_PROGRESS: (S.FIXED, S.OPEN),
    S.FIXED: (S.VERIFIED, S.OPEN),
    S.VERIFIED: (S.CLOSED, S.OPEN),
    S.CLOSED: (S.OPEN,),
    S.REJECTED: (S.OPEN,),
    S.DEFERRED: (S.OPEN,),
}
# Moving back to open from these states is a reopen: it counts towards the reopen rate.
REOPEN_FROM = frozenset({S.FIXED, S.VERIFIED, S.CLOSED})
# Leaving a defect in these states needs a short reason, so the decision can be revisited.
NEEDS_NOTE = frozenset({S.REJECTED, S.DEFERRED})
# A defect counts as resolved (closed_at set) in these states.
RESOLVED = frozenset({S.CLOSED, S.REJECTED})
# Still needs someone's attention.
ACTIVE = frozenset({S.NEW, S.OPEN, S.IN_PROGRESS, S.FIXED})


@dataclass(frozen=True)
class Move:
    to: S
    reopen: bool


class TransitionError(ValueError):
    pass


def allowed(current: S) -> tuple[S, ...]:
    return TRANSITIONS[current]


def check(current: S, to: S, *, note: str) -> Move:
    """Validate a status change; raise TransitionError with a plain-language reason."""
    if to not in TRANSITIONS[current]:
        options = ", ".join(s.value.replace("_", " ") for s in TRANSITIONS[current])
        raise TransitionError(f"A {current.value.replace('_', ' ')} defect can move to: {options}.")
    if to in NEEDS_NOTE and not note.strip():
        raise TransitionError(f"Say why the defect is {to.value}.")
    return Move(to=to, reopen=to == S.OPEN and current in REOPEN_FROM)
