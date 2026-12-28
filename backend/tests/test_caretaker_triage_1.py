import pytest
from testforge.defects.triage import similarity, likely_duplicates

def test_similarity_empty_sets():
    # Both strings contain only stop words, resulting in empty word sets.
    assert similarity("a an the", "to and but") == 0.0

def test_likely_duplicates_no_error():
    # Ensure likely_duplicates handles empty-word texts without raising and returns no candidates.
    result = likely_duplicates("a an the", [(1, "to and but")])
    assert result == []
