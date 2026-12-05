"""Playwright report parsing, failure signatures and draft text, on a real 1.65.2 report."""

import json
from pathlib import Path
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st

from testforge.models import DefectSeverity, Priority
from testforge.playwright import drafts, report
from testforge.playwright.report import ParsedTest, ReportError

FIXTURE = Path(__file__).parents[1] / "fixtures" / "playwright" / "checkout-report.json"


def real() -> bytes:
    return FIXTURE.read_bytes()


def minimal(**over: Any) -> bytes:
    body: dict[str, Any] = {"config": {"version": "1.65.2"}, "suites": [], "errors": []} | over
    return json.dumps(body).encode()


def test_flattens_one_row_per_test_per_project() -> None:
    parsed = report.parse(real())
    assert parsed.tool_version == "1.65.2" and len(parsed.tests) == 14
    assert {t.project for t in parsed.tests} == {"desktop", "mobile"}
    assert parsed.started_at is not None and parsed.duration_ms and parsed.warnings == []
    coupon = next(t for t in parsed.tests if t.spec_title == "applies a coupon to the total")
    assert coupon.title_path == ("checkout.spec.ts", "Checkout", "applies a coupon to the total")
    assert coupon.tags == ("smoke",) and coupon.retries == 1  # final attempt is the retry
    assert coupon.error is not None and "\x1b" not in coupon.error.message
    assert coupon.error.location.startswith("checkout.spec.ts:")


def test_failures_exclude_flaky_skipped_and_expected_failures() -> None:
    parsed = report.parse(real())
    failing = sorted({t.spec_title for t in parsed.tests if t.is_failure})
    assert failing == ["applies a coupon to the total", "pays with a saved card"]
    flaky = [t for t in parsed.tests if t.outcome == "flaky"]
    assert len(flaky) == 2 and not any(t.is_failure for t in flaky)


def test_attachment_paths_kept_bodies_dropped() -> None:
    parsed = report.parse(real())
    paths = [a["path"] for t in parsed.tests for a in t.attachments]
    assert paths and all(not p.startswith("data:") for p in paths)
    assert all(
        set(a) == {"name", "content_type", "path"} for t in parsed.tests for a in t.attachments
    )


@pytest.mark.parametrize(
    ("data", "message"),
    [
        (b"{not json", "isn't valid JSON"),
        (b"\xff\xfe", "isn't UTF-8"),
        (json.dumps({"suites": []}).encode(), "doesn't look like a Playwright"),
        (json.dumps([1, 2]).encode(), "isn't a JSON object"),
        (b"[" * 100 + b"]" * 100, "nested too deeply"),
    ],
)
def test_bad_files_are_refused_with_a_reason(data: bytes, message: str) -> None:
    with pytest.raises(ReportError, match=message):
        report.parse(data)


def test_size_cap() -> None:
    with pytest.raises(ReportError, match="20 MB"):
        report.parse(b" " * (report.MAX_BYTES + 1))


def test_unknown_fields_ignored_and_old_version_warned() -> None:
    parsed = report.parse(minimal(config={"version": "1.30.0", "future": 1}, shiny=True))
    assert parsed.tests == [] and "older than 1.40" in parsed.warnings[0]


def test_secrets_are_redacted() -> None:
    text = report.clean("Bearer abcdefghijkl token=xyz sk-1234567890abcdef password: hunter2", 500)
    assert "abcdefghijkl" not in text and "xyz" not in text and "hunter2" not in text
    assert "sk-1234567890abcdef" not in text


# ---------- signatures and grouping ----------


def test_same_failure_in_two_browsers_is_one_group() -> None:
    groups = drafts.group_failures(report.parse(real()).tests)
    assert len(groups) == 2
    assert all(len(g.tests) == 2 for g in groups)
    assert all({t.project for t in g.tests} == {"desktop", "mobile"} for g in groups)


def _failure(message: str, location: str = "a.spec.ts:10", title: str = "t") -> ParsedTest:
    return ParsedTest(
        external_id=title, title_path=("a.spec.ts", title), file="a.spec.ts", line=10,
        project="chromium", tags=(), outcome="unexpected", expected_status="passed",
        final_status="failed", retries=0, duration_ms=1,
        error=report.ErrorInfo(message=message, location=location), attachments=(),
    )  # fmt: skip


def test_volatile_parts_do_not_split_groups() -> None:
    wait = "exceeded waiting for locator('#pay-btn') id"
    a = _failure(f"Timeout 5000ms {wait} 3f2a9c1e-1111-4222-8333-444455556666")
    b = _failure(f"Timeout 3000ms {wait} 0a0a0a0a-1111-4222-8333-444455556666")
    other_line = _failure(a.error.message if a.error else "", location="a.spec.ts:11")
    other_selector = _failure("Timeout 5000ms exceeded waiting for locator('#cancel')")
    assert drafts.signature(a) == drafts.signature(b)
    assert drafts.signature(a) != drafts.signature(other_line)
    assert drafts.signature(a) != drafts.signature(other_selector)


@given(st.text(max_size=300))
def test_normalising_is_idempotent_and_never_crashes(text: str) -> None:
    once = drafts.normalise(text)
    assert drafts.normalise(once) == once


# ---------- draft text ----------


def test_draft_text_for_a_single_spec_group() -> None:
    groups = drafts.group_failures(report.parse(real()).tests)
    coupon = next(g for g in groups if g.first.spec_title.startswith("applies"))
    text = drafts.draft_for(coupon, run_name="Nightly", environment="staging", version="1.65.2")
    assert text.title == "[Assertion] applies a coupon to the total (checkout.spec.ts)"
    assert text.severity == DefectSeverity.MAJOR and text.priority == Priority.HIGH  # @smoke
    assert "Grouped 2 failure(s)" in text.description and "desktop, mobile" in text.description
    assert text.steps_to_reproduce.startswith("Run: npx playwright test")
    pay = next(g for g in groups if g.first.spec_title.startswith("pays"))
    pay_text = drafts.draft_for(pay, run_name="Nightly", environment="", version="1.65.2")
    assert pay_text.title.startswith("[Timeout] pays with a saved card")
    assert pay_text.severity == DefectSeverity.MINOR


def test_many_specs_title_and_cap() -> None:
    tests = [_failure("boom", title=f"case {i} " + "x" * 50) for i in range(6)]
    (group,) = drafts.group_failures(tests)
    text = drafts.draft_for(group, run_name="r", environment="", version="1.65.2")
    assert text.title == "[Error] 6 tests fail at a.spec.ts:10"
    assert text.severity == DefectSeverity.MAJOR  # five or more tests
    long = drafts.FailureGroup("s", [_failure("x", title="y" * 300)])
    capped = drafts.draft_for(long, run_name="r", environment="", version="v")
    assert len(capped.title) <= drafts.MAX_TITLE


def test_suite_that_failed_to_start() -> None:
    parsed = report.parse(minimal(errors=[{"message": "Error: Cannot find module 'x'"}]))
    text = drafts.global_error_draft(parsed.global_errors, version=parsed.tool_version)
    assert (
        text.title == "[Error] The test suite failed to start"
        and "Cannot find module" in text.actual_result
    )
