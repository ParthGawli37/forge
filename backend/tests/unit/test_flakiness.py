"""Flaky test detection is a pure function: every score below is worked out by hand (ADR 0029)."""

from datetime import UTC, datetime, timedelta

import pytest

from testforge.flakiness.detection import (
    Execution,
    analyse,
    build_conflicts,
    detect,
    flip_signal,
    noisy_or,
    transitions,
)

T0 = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)
_counter = iter(range(10_000))


def exe(
    passed: bool,
    *,
    title: str = "Login",
    key: str | None = None,
    browser: str = "",
    build: str = "",
    retried: bool = False,
    error: str = "",
    signature: str | None = None,
    family: str = "",
    i: int | None = None,
) -> Execution:
    n = next(_counter) if i is None else i
    return Execution(
        key=key or f"case:{title}",
        title=title,
        browser=browser,
        location="login.spec.ts:10",
        test_case_id=None,
        passed=passed,
        retried_pass=retried,
        run_id=f"00000000-0000-4000-8000-{n:012d}",
        run_name=f"Run {n}",
        build=build,
        at=T0 + timedelta(hours=n),
        error=error,
        signature=signature,
        family=family,
    )


def seq(pattern: str, **kw: object) -> list[Execution]:
    """'P' passed, 'F' failed, 'R' passed on a retry; one run an hour, in order."""
    return [
        exe(c != "F", retried=c == "R", i=i, **kw)  # type: ignore[arg-type]
        for i, c in enumerate(pattern)
    ]


def test_transitions_and_flip_signal() -> None:
    assert transitions([True, True, False, False]) == 1
    assert flip_signal([True] * 4 + [False] * 4) == 0.0  # one change: a regression
    assert flip_signal([True, False] * 3) == 1.0  # 5 changes, 4 beyond the first, over 4
    assert flip_signal([True, False, True, True, True]) == pytest.approx(1 / 3)
    assert flip_signal([True, False]) == 0.0  # too short to tell


def test_noisy_or_combines_without_passing_100() -> None:
    assert noisy_or(0.0, 0.0, 0.0) == 0
    assert noisy_or(0.5, 0.0, 0.0) == 50
    assert noisy_or(0.5, 0.5, 0.0) == 75
    assert noisy_or(1.0, 1.0, 1.0) == 100


def test_build_conflicts_count_only_builds_run_twice() -> None:
    history = [
        exe(True, build="1.0"),
        exe(False, build="1.0"),  # both outcomes in 1.0
        exe(True, build="1.1"),
        exe(True, build="1.1"),
        exe(False, build="1.2"),  # run once: not evidence
        exe(False),  # no label: skipped
    ]
    assert build_conflicts(history) == (1, 2)


def test_alternating_history_is_flaky_with_reasons_and_quarantine() -> None:
    f = analyse(seq("PFPFPFPFPF"))
    assert (f.verdict, f.score, f.confidence) == ("flaky", 100, "high")
    assert (f.executions, f.passes, f.failures, f.transitions) == (10, 5, 5, 9)
    assert f.reasons == ["Outcome changed 9 times in 10 runs."]
    assert f.recommendation.action == "quarantine"
    assert [p.outcome for p in f.timeline][:3] == ["passed", "failed", "passed"]


def test_quarantine_needs_more_than_a_few_runs() -> None:
    assert analyse(seq("PFPF")).recommendation.action == "investigate"  # score 100, low
    assert analyse(seq("PFPFP")).recommendation.action == "quarantine"  # score 100, medium
    medium_mild = analyse(seq("PPPPPPPFP"))  # 2 changes over 9: flip 1/7, score 14
    assert medium_mild.verdict == "stable"


def test_a_regression_is_failing_not_flaky() -> None:
    f = analyse(seq("PPPPFFFFFFFFFFFFFFFF"))
    assert (f.verdict, f.score) == ("failing", 0)
    assert "A single change looks like a regression or a fix, not flakiness." in f.reasons
    assert f.recommendation.action == "fix"


def test_a_fix_is_stable() -> None:
    f = analyse(seq("FFFFPPPPPP"))
    assert (f.verdict, f.score, f.recommendation.action) == ("stable", 0, "none")


def test_passing_on_retry_is_flaky_even_with_little_history() -> None:
    f = analyse(seq("PR"))
    # retry 1/2 = 0.5; no builds; 2 runs, so no flip signal: score 50.
    assert (f.verdict, f.score, f.confidence) == ("flaky", 50, "low")
    assert f.reasons[0] == "Passed only on a retry in 1 of 2 runs."
    assert f.recommendation.action == "investigate"
    assert any("passes when retried" in h for h in f.hints)
    assert f.timeline[-1].outcome == "retried"


def test_one_retry_in_many_runs_is_a_suspect() -> None:
    f = analyse(seq("PPPPPPPPPR"))
    # retry 1/10 = 0.1; nothing else: score 10, below suspect (15): stable.
    assert (f.score, f.verdict) == (10, "stable")
    g = analyse(seq("PPPPPR"))  # 1/6 = 0.1667: score 17
    assert (g.score, g.verdict, g.recommendation.action) == (17, "suspect", "monitor")


def test_same_build_conflict_adds_evidence() -> None:
    history = [
        exe(True, build="2.0", i=0),
        exe(False, build="2.0", i=1),
        exe(True, build="2.1", i=2),
        exe(True, build="2.1", i=3),
    ]
    f = analyse(history)
    # build 1/2 = 0.5; flip: 2 changes, 1 beyond the first, over 2 = 0.5; 1-(0.5*0.5) = 75.
    assert (f.build_signal, f.flip_signal, f.score, f.verdict) == (0.5, 0.5, 75, "flaky")
    assert "Both passed and failed within the same build in 1 of 2 builds run more than once." in (
        f.reasons
    )


def test_too_little_history_is_insufficient() -> None:
    f = analyse(seq("PF"))
    assert f.verdict == "insufficient"
    assert f.reasons[-1] == "Only 2 runs so far; 3 are needed."


def test_only_the_latest_thirty_runs_count() -> None:
    f = analyse(seq("PF" * 10 + "P" * 30))
    assert (f.executions, f.verdict) == (30, "stable")


def test_hints_name_timeouts_and_different_failure_modes() -> None:
    timeout = "TimeoutError: locator.click: Timeout 5000ms exceeded."
    history = [
        exe(True, i=0),
        exe(False, error=timeout, signature="aaa", i=1),
        exe(True, i=2),
        exe(False, error=timeout, signature="bbb", i=3),
        exe(True, i=4),
    ]
    f = analyse(history)
    assert f.verdict == "flaky"
    assert f.hints[0].startswith("Most failures are timeouts")
    assert f.hints[1].startswith("It fails in 2 different ways")


def test_detect_groups_sorts_counts_and_spots_browser_specific_flakiness() -> None:
    def browser_run(pattern: str, browser: str) -> list[Execution]:
        return seq(pattern, key=f"ext:abc|{browser}", browser=browser, family="ext:abc")

    executions = [
        *browser_run("PFPFPF", "webkit"),
        *browser_run("PPPPPP", "chromium"),
        *seq("PPPPFF", key="case:pay", title="Pay"),  # regression, latest failed
        *seq("PPFFFF", key="case:refund", title="Refund"),  # failing 4/6 < 0.8: stable
        *seq("P", key="case:new", title="New"),
    ]
    summary = detect(executions)
    assert summary.analysed == 5
    assert summary.counts == {
        "flaky": 1,
        "suspect": 0,
        "failing": 0,
        "stable": 3,
        "insufficient": 1,
    }
    [webkit] = summary.findings
    assert (webkit.browser, webkit.verdict) == ("webkit", "flaky")
    assert any(h.startswith("It is stable in chromium") for h in webkit.hints)


def test_findings_put_flaky_before_suspect_before_failing() -> None:
    executions = [
        *seq("FFFFFFFFFF", key="case:broken", title="Broken"),
        *seq("PPPPPR", key="case:sus", title="Sus"),
        *seq("PFPFPF", key="case:flaky", title="Flaky"),
    ]
    order = [(f.title, f.verdict) for f in detect(executions).findings]
    assert order == [("Flaky", "flaky"), ("Sus", "suspect"), ("Broken", "failing")]


def test_an_empty_history_is_refused() -> None:
    with pytest.raises(ValueError):
        analyse([])
