"""FORGE CORE activity tracking: a per-user, per-workspace timeline of work, optional manual
time entries, summaries, and the XP, level and streak math that gamification reads.

Products record events (``record``) inside their own transactions; FORGE CORE stores, sums and
summarises them. XP is computed on the server from recorded events, so it can't be faked by a
browser."""

from forge_core.activity.progress import (
    XP_APPROVAL_APPROVED,
    XP_RUN_SUCCEEDED,
    level_for,
    level_start,
    rank_for,
    streak_days,
)
from forge_core.activity.service import record

__all__ = [
    "XP_APPROVAL_APPROVED",
    "XP_RUN_SUCCEEDED",
    "level_for",
    "level_start",
    "rank_for",
    "record",
    "streak_days",
]
