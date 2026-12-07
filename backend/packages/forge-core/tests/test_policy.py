"""The autonomy policy as a full matrix: every effect at every level (ADR 0033)."""

import pytest

from forge_core.runtime.policy import AUTONOMY_LEVELS, approves_together, needs_approval, rank
from forge_core.runtime.tools import EFFECTS

# effect -> (assist, supervised, autonomous): does the step wait for a person?
EXPECTED = {
    "read": (False, False, False),
    "write_reversible": (True, True, False),
    "external": (True, True, False),
    "write_final": (True, True, True),
}


@pytest.mark.parametrize("effect", EFFECTS)
@pytest.mark.parametrize("level", AUTONOMY_LEVELS)
def test_needs_approval_matrix(effect: str, level: str) -> None:
    assert needs_approval(effect, level) is EXPECTED[effect][rank(level)]  # type: ignore[arg-type]


def test_every_effect_is_covered() -> None:
    assert set(EXPECTED) == set(EFFECTS)


def test_nothing_final_ever_runs_unasked() -> None:
    assert all(needs_approval("write_final", level) for level in AUTONOMY_LEVELS)


def test_only_supervised_reversible_writes_share_one_approval() -> None:
    together = {(e, a) for e in EFFECTS for a in AUTONOMY_LEVELS if approves_together(e, a)}
    assert together == {("write_reversible", "supervised")}


def test_levels_are_ordered_from_most_careful() -> None:
    assert [rank(a) for a in ("assist", "supervised", "autonomous")] == [0, 1, 2]
