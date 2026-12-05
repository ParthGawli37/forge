"""Pure progress math: levels, ranks, streaks, achievements."""

from datetime import date, timedelta

import pytest

from forge_core.activity import level_for, level_start, rank_for, streak_days
from testforge.progress import SuiteStats, achievements, is_complete


@pytest.mark.parametrize(
    ("xp", "level"), [(-5, 1), (0, 1), (49, 1), (50, 2), (199, 2), (200, 3), (450, 4), (5000, 11)]
)
def test_level_for(xp: int, level: int) -> None:
    assert level_for(xp) == level
    assert level_start(level) <= max(xp, 0) < level_start(level + 1)


def test_ranks_come_in_pairs_and_cap() -> None:
    assert [rank_for(n) for n in (1, 2, 3, 10, 11, 40)] == [
        "Bug Spotter",
        "Bug Spotter",
        "Edge-Case Explorer",
        "Test Architect",
        "QA Legend",
        "QA Legend",
    ]


def test_streak_counts_back_and_survives_until_a_full_day_is_missed() -> None:
    today = date(2026, 12, 5)
    days = {today - timedelta(days=n) for n in (1, 2, 3, 5)}
    assert streak_days(days, today) == 3  # nothing today yet: still alive from yesterday
    assert streak_days(days | {today}, today) == 4
    assert streak_days({today - timedelta(days=2)}, today) == 0
    assert streak_days([], today) == 0


def test_complete_needs_an_expected_result_on_every_step() -> None:
    assert not is_complete([])
    assert not is_complete([{"action": "a", "expected": "b"}, {"action": "c", "expected": " "}])
    assert is_complete([{"action": "a", "expected": "b"}])


def test_achievements_match_the_dashboard_rules() -> None:
    earned = {a.id for a in achievements(SuiteStats(), 0) if a.earned}
    assert earned == set()
    stats = SuiteStats(projects=1, cases=6, ready=5, active=5, complete=5, risky=1, risky_ready=1)
    by_id = {a.id: a for a in achievements(stats, 7)}
    assert {k for k, a in by_id.items() if a.earned} == {
        "launch",
        "first-case",
        "ready-5",
        "proven",
        "risk-tamer",
        "streak-3",
        "streak-7",
    }
    assert (by_id["ready-25"].current, by_id["ready-25"].target) == (5, 25)
    assert (by_id["streak-3"].current, by_id["streak-3"].target) == (3, 3)  # capped
    # a risky case that isn't ready blocks risk-tamer; no risky cases at all doesn't earn it
    assert not {a.id: a for a in achievements(SuiteStats(risky=2, risky_ready=1), 0)}[
        "risk-tamer"
    ].earned
    half = SuiteStats(active=6, complete=5)
    assert not {a.id: a for a in achievements(half, 0)}["proven"].earned
