import pytest
from testforge.transfer.mapping import build_cases, suggest_mapping
from testforge.transfer.tables import Table

def test_build_cases_missing_columns():
    headers = ["Title", "Steps", "Expected"]
    rows = [
        ["Case 1", "Step 1", "Result 1"],
        ["Case 2"]  # missing Steps and Expected columns
    ]
    table = Table(headers=headers, rows=rows)
    mapping = suggest_mapping(headers)
    # Should not raise IndexError
    result = build_cases(table, mapping)
    assert len(result.cases) == 2
    assert result.cases[0].title == "Case 1"
    assert result.cases[0].steps == [{"action": "Step 1", "expected": "Result 1"}]
    assert result.cases[1].title == "Case 2"
    assert result.cases[1].steps == []
