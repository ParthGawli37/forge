"""Test-design techniques produce exact, checkable outputs."""

from decimal import Decimal as D
from itertools import product

import pytest

from testforge.techniques.boundaries import TechniqueError, boundary_values, fmt, partitions
from testforge.techniques.decision_table import decision_table
from testforge.techniques.pairwise import pairwise, uncovered_pairs
from testforge.techniques.risk import score_risk


def _values(items: list) -> list[tuple[str, bool]]:  # type: ignore[type-arg]
    return [(fmt(v.value), v.valid) for v in items]


def test_two_point_boundaries() -> None:
    assert _values(boundary_values(D(18), D(65))) == [
        ("17", False),
        ("18", True),
        ("65", True),
        ("66", False),
    ]


def test_three_point_boundaries_with_a_decimal_step() -> None:
    got = _values(boundary_values(D("0.01"), D("100"), D("0.01"), three_point=True))
    assert got == [
        ("0", False),
        ("0.01", True),
        ("0.02", True),
        ("99.99", True),
        ("100", True),
        ("100.01", False),
    ]


def test_a_single_value_range_does_not_repeat_values() -> None:
    assert _values(boundary_values(D(5), D(5), three_point=True)) == [
        ("4", False),
        ("5", True),
        ("6", False),
    ]


@pytest.mark.parametrize(
    ("low", "high", "step", "message"),
    [
        (D(10), D(1), D(1), "greater than the maximum"),
        (D(1), D(2), D(0), "step"),
        (D(1), D(10) ** 20, D(1), "too large"),
    ],
)
def test_bad_ranges_are_explained(low: D, high: D, step: D, message: str) -> None:
    with pytest.raises(TechniqueError, match=message):
        boundary_values(low, high, step)


def test_partitions_have_one_valid_class_and_representatives_inside_each() -> None:
    below, inside, above = partitions(D(1), D(100))
    assert (below.valid, inside.valid, above.valid) == (False, True, False)
    assert below.representative < D(1) <= inside.representative <= D(100) < above.representative


@pytest.mark.parametrize(
    "parameters",
    [
        {"browser": ["chrome", "firefox", "safari"], "os": ["windows", "mac"]},
        {"a": ["1", "2", "3"], "b": ["1", "2", "3"], "c": ["1", "2", "3"], "d": ["1", "2", "3"]},
        {
            "browser": ["chrome", "firefox", "safari", "edge"],
            "os": ["windows", "mac", "linux"],
            "lang": ["en", "de"],
            "user": ["guest", "member", "admin"],
            "network": ["wifi", "4g"],
        },
    ],
)
def test_pairwise_covers_every_pair_with_fewer_rows(parameters: dict[str, list[str]]) -> None:
    names, rows = pairwise(parameters)
    assert names == list(parameters)
    assert uncovered_pairs(parameters, rows) == set()
    full = len(list(product(*parameters.values())))
    assert len(rows) <= full
    if len(parameters) > 2:
        assert len(rows) < full


def test_pairwise_is_small_for_the_classic_case() -> None:
    # 3^4 = 81 combinations; the optimum is 9 rows. Greedy IPOG should stay close.
    params = {k: ["1", "2", "3"] for k in "abcd"}
    assert len(pairwise(params)[1]) <= 11


def test_pairwise_is_deterministic_and_validates_input() -> None:
    params = {"x": ["a", "b"], "y": ["c", "d"], "z": ["e", "f"]}
    assert pairwise(params) == pairwise(params)
    with pytest.raises(TechniqueError, match="at least two"):
        pairwise({"x": ["a"]})
    with pytest.raises(TechniqueError, match="no values"):
        pairwise({"x": ["a"], "y": [" "]})


def test_decision_table_lists_every_rule_in_stable_order() -> None:
    rules = decision_table(["logged in", "has items", "logged in"])
    assert len(rules) == 4
    assert rules[0] == {"logged in": True, "has items": True}
    assert rules[-1] == {"logged in": False, "has items": False}
    with pytest.raises(TechniqueError, match="128 rules"):
        decision_table([f"c{i}" for i in range(7)])


@pytest.mark.parametrize(
    ("likelihood", "impact", "score", "level"),
    [(1, 1, 1, "low"), (2, 3, 6, "medium"), (3, 5, 15, "high"), (5, 5, 25, "high")],
)
def test_risk_scores_and_bands(likelihood: int, impact: int, score: int, level: str) -> None:
    risk = score_risk(likelihood, impact)
    assert (risk.score, risk.level) == (score, level)


def test_risk_rejects_out_of_scale_ratings() -> None:
    with pytest.raises(TechniqueError):
        score_risk(0, 6)
