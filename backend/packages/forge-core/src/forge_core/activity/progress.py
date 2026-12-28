"""Pure progress math: level from XP, rank names, and streaks from activity days.

These mirror the dashboard's rules (agreed 5 Dec 2026) so client and server agree.
"""

import math
from collections.abc import Iterable
from datetime import date, timedelta

XP_PER_LEVEL_UNIT = 50
# Product-independent rewards (agent runtime). Products define their own (e.g. TESTFORGE).
XP_RUN_SUCCEEDED = 20
XP_APPROVAL_APPROVED = 5
RANKS = (
    "Bug Spotter",
    "Edge-Case Explorer",
    "Regression Ranger",
    "Quality Guardian",
    "Test Architect",
    "QA Legend",
)


def level_for(xp: int) -> int:
    """level = floor(sqrt(xp / 50)) + 1; level n starts at 50 * (n - 1)^2 XP."""
    # isqrt(floor(x)) == floor(sqrt(x)) for x >= 0, and stays exact for any size of int.
    return math.isqrt(max(xp, 0) // XP_PER_LEVEL_UNIT) + 1


def level_start(level: int) -> int:
    return XP_PER_LEVEL_UNIT * (level - 1) ** 2


def rank_for(level: int) -> str:
    """Ranks come in pairs of levels; 11 and above is the top rank."""
    return RANKS[min(max((level - 1) // 2, 0), len(RANKS) - 1)]


def streak_days(active_days: Iterable[date], today: date) -> int:
    """Consecutive days with activity ending today, or yesterday if today has none yet (a
    streak isn't lost until a whole day passes without activity)."""
    days = set(active_days)
    cursor = today if today in days else today - timedelta(days=1)
    count = 0
    while cursor in days:
        count += 1
        cursor -= timedelta(days=1)
    return count
