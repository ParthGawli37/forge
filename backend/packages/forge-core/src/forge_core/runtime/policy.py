"""Autonomy: which steps FORGE may run on its own, decided in code, never by a prompt (ADR 0033).

Three levels, chosen per run and capped per workspace by an Owner:

- ``assist``: FORGE analyses. Every step that is not ``read`` waits for the person's approval,
  one step at a time.
- ``supervised``: FORGE asks once for the plan's reversible writes (one approval covers all of
  them) and still asks for each final or external step.
- ``autonomous``: FORGE runs reversible writes and external steps itself; final steps still
  wait for a person. Nothing irreversible ever runs without approval.
"""

from typing import Literal

from forge_core.runtime.tools import Effect

type Autonomy = Literal["assist", "supervised", "autonomous"]
AUTONOMY_LEVELS: tuple[Autonomy, ...] = ("assist", "supervised", "autonomous")
DEFAULT_AUTONOMY: Autonomy = "supervised"


def rank(level: Autonomy) -> int:
    return AUTONOMY_LEVELS.index(level)


def needs_approval(effect: Effect, autonomy: Autonomy) -> bool:
    if effect == "read":
        return False
    if effect == "write_final":
        return True
    return autonomy != "autonomous"


def approves_together(effect: Effect, autonomy: Autonomy) -> bool:
    """Whether one plan-level approval covers this step together with others like it."""
    return autonomy == "supervised" and effect == "write_reversible"
