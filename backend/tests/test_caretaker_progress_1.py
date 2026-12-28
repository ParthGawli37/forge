# backend/packages/forge-core/tests/test_progress_rank.py
"""Tests for rank_for edge cases"""

from forge_core.activity.progress import rank_for


def test_rank_for_nonpositive_levels():
    # level 0 and negative levels should map to the first rank, not the top rank
    assert rank_for(0) == "Bug Spotter"
    assert rank_for(-5) == "Bug Spotter"
