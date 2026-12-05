"""Decision tables: every combination of true/false conditions, one rule per column."""

from collections.abc import Sequence
from itertools import product

from testforge.techniques.boundaries import TechniqueError

MAX_CONDITIONS = 6  # 64 rules; beyond that, use pairwise or split the logic


def decision_table(conditions: Sequence[str]) -> list[dict[str, bool]]:
    """Rules in binary order (all true first), so rule numbers are stable and reviewable."""
    names = list(dict.fromkeys(c.strip() for c in conditions if c.strip()))
    if not names:
        raise TechniqueError("Name at least one condition.")
    if len(names) > MAX_CONDITIONS:
        raise TechniqueError(
            f"{len(names)} conditions make {2 ** len(names)} rules. Split it up or use pairwise."
        )
    return [
        dict(zip(names, combo, strict=True)) for combo in product((True, False), repeat=len(names))
    ]
