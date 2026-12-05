"""Learning Lab graders: every mission has a model answer that passes and common mistakes
that lose the right points with useful feedback."""

from typing import Any

import pytest

from forge_core.errors import InvalidError
from testforge.learning.grading import PASS_MARK
from testforge.learning.missions import BY_ID, MISSIONS

MODEL_ANSWERS: dict[str, dict[str, Any]] = {
    "boundary-quantity": {
        "values": [
            {"value": v, "accepted": 1 <= int(v) <= 10} for v in ["0", "1", "2", "9", "10", "11"]
        ]
    },
    "partitions-age": {
        "picks": [
            {"value": "10", "expected": "rejected_too_young"},
            {"value": "30", "expected": "accepted"},
            {"value": "70", "expected": "accepted_senior"},
            {"value": "abc", "expected": "rejected_invalid"},
        ]
    },
    "bug-report-coupon": {
        "title": "Coupon SAVE10 sets checkout total to 0.00",
        "steps": "1. Add a 100.00 item to the cart\n2. Open checkout\n3. Apply coupon SAVE10",
        "expected": "Total is 90.00",
        "actual": "Total is 0.00",
        "environment": "staging, Chrome 131",
        "severity": "major",
    },
    "severity-priority": {
        "ratings": [
            {"id": "s1", "severity": "critical", "priority": "critical"},
            {"id": "s2", "severity": "trivial", "priority": "high"},
            {"id": "s3", "severity": "major", "priority": "low"},
            {"id": "s4", "severity": "trivial", "priority": "low"},
        ]
    },
    "decision-table-shipping": {
        "rules": [
            {"customer": "member", "order": "50_or_more", "outcome": "free"},
            {"customer": "member", "order": "under_50", "outcome": "standard"},
            {"customer": "guest", "order": "50_or_more", "outcome": "standard"},
            {"customer": "guest", "order": "under_50", "outcome": "standard_fee"},
        ]
    },
    "playwright-timeout": {
        "kind": "timeout",
        "cause": "selector_changed",
        "next_step": "update_locator",
    },
}


def test_every_mission_has_a_model_answer_and_an_article() -> None:
    assert {m.id for m in MISSIONS} == set(MODEL_ANSWERS)
    assert len({m.skill for m in MISSIONS}) == len(MISSIONS)


@pytest.mark.parametrize("mission_id", list(MODEL_ANSWERS))
def test_model_answer_scores_full_marks(mission_id: str) -> None:
    grade = BY_ID[mission_id].grade(MODEL_ANSWERS[mission_id])
    assert grade.score == 100 and grade.passed
    assert all(c.met for c in grade.criteria)


def test_boundaries_missing_edge_and_wrong_expectation() -> None:
    grade = BY_ID["boundary-quantity"].grade(
        {
            "values": [
                {"value": "1", "accepted": True},
                {"value": "10", "accepted": False},
                {"value": "5", "accepted": True},
            ]
        }
    )
    edges, expected = grade.criteria[0], grade.criteria[1]
    assert edges.points == 25 and "0, 11" in edges.feedback
    assert expected.points == 0 and "10" in expected.feedback
    assert not grade.passed


def test_two_point_boundaries_still_pass() -> None:
    answer = {
        "values": [{"value": v, "accepted": v in {"1", "10"}} for v in ["0", "1", "10", "11"]]
    }
    grade = BY_ID["boundary-quantity"].grade(answer)
    assert grade.score == 90 and grade.passed


def test_partitions_need_invalid_input_and_one_value_each() -> None:
    grade = BY_ID["partitions-age"].grade(
        {
            "picks": [
                {"value": "20", "expected": "accepted"},
                {"value": "30", "expected": "accepted"},
                {"value": "10", "expected": "rejected_too_young"},
                {"value": "70", "expected": "accepted_senior"},
            ]
        }
    )
    assert "not a number" in grade.criteria[0].feedback and grade.criteria[2].points == 0
    assert grade.score == 37 + 30 and not grade.passed  # 3/4 of 50 rounded down, outcomes right


def test_vague_bug_report_fails() -> None:
    grade = BY_ID["bug-report-coupon"].grade(
        MODEL_ANSWERS["bug-report-coupon"]
        | {"title": "Bug in checkout", "steps": "apply coupon", "severity": "minor"}
    )
    names = {c.name for c in grade.criteria if not c.met}
    assert names == {"Specific title", "Numbered steps", "Severity"} and not grade.passed


def test_severity_partial_credit() -> None:
    good = MODEL_ANSWERS["severity-priority"]["ratings"]
    s3_wrong_priority = {"id": "s3", "severity": "major", "priority": "high"}
    answer = {"ratings": [s3_wrong_priority, good[0], good[1], good[3]]}
    grade = BY_ID["severity-priority"].grade(answer)
    s3 = next(c for c in grade.criteria if c.name == "Scenario 3")
    assert s3.points == 13 and "priority should be low or medium" in s3.feedback
    assert grade.score == 88


def test_bad_shapes_are_explained() -> None:
    with pytest.raises(InvalidError, match="Check your answer"):
        BY_ID["playwright-timeout"].grade({"kind": "nonsense"})
    with pytest.raises(InvalidError, match="each of the four"):
        BY_ID["severity-priority"].grade(
            {"ratings": [{"id": "s1", "severity": "critical", "priority": "high"}] * 4}
        )


def test_pass_mark() -> None:
    assert PASS_MARK == 70
