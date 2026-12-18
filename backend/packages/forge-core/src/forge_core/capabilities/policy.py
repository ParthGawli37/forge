"""allow / ask / deny: what an actor may do with a capability of a given effect."""

from collections.abc import Mapping
from typing import Literal

from forge_core.runtime.tools import Effect

type Grant = Literal["allow", "ask", "deny"]
GRANTS: tuple[Grant, ...] = ("allow", "ask", "deny")

DEFAULT_GRANTS: Mapping[Effect, Grant] = {
    "read": "allow",
    "write_reversible": "ask",
    "write_final": "ask",
    "external": "deny",
}


def decide(effect: Effect, grant: Grant | None) -> Grant:
    """The decision for one call: the Owner's grant if set, else the effect's default.
    ``write_final`` is capped at ``ask``: a person always approves hard-to-undo actions."""
    decision = grant or DEFAULT_GRANTS[effect]
    if effect == "write_final" and decision == "allow":
        return "ask"
    return decision
