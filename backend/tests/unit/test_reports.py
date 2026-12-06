"""Report metrics are pure functions: every number below is worked out by hand."""

from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from testforge.flakiness.detection import Finding, analyse
from testforge.reports.metrics import (
    TREND_RUNS,
    CaseRow,
    DefectRow,
    RunRow,
    case_metrics,
    defect_metrics,
    flaky_top,
    insights,
    run_trend,
)
from tests.unit.test_flakiness import exe

NOW = datetime(2026, 12, 5, 12, 0, tzinfo=UTC)  # a Saturday
IST = ZoneInfo("Asia/Kolkata")


def _run(name: str, day: int, passed: int, failed: int, skipped: int = 0) -> RunRow:
    return RunRow(name, "manual", NOW - timedelta(days=day), passed, failed, 0, skipped, 0)


def _defect(
    status: str,
    severity: str = "major",
    age: float = 1,
    closed_after: float | None = None,
    reopens: int = 0,
) -> DefectRow:
    created = NOW - timedelta(days=age)
    closed = created + timedelta(days=closed_after) if closed_after is not None else None
    return DefectRow(severity, status, created, closed, reopens)


def test_case_metrics_leave_out_deprecated_cases() -> None:
    m = case_metrics(
        [
            CaseRow("ready", "high", True, "passed"),
            CaseRow("ready", "low", False, None),
            CaseRow("draft", "medium", False, None),
            CaseRow("deprecated", "critical", True, "failed"),
        ]
    )
    assert (m.active, m.ready, m.draft, m.complete, m.never_executed_ready) == (3, 2, 1, 1, 1)
    assert m.readiness == round(2 / 3, 4)
    assert m.by_priority == {"critical": 0, "high": 1, "medium": 1, "low": 1}
    assert m.last_results == {"not_run": 2, "passed": 1}
    assert case_metrics([]).readiness is None


def test_trend_keeps_the_latest_runs_oldest_first_and_excludes_skipped_from_pass_rate() -> None:
    runs = [_run(f"R{d}", d, 3, 1, skipped=5) for d in range(15)]
    trend = run_trend(runs)
    assert len(trend) == TREND_RUNS
    assert [p.name for p in trend][-2:] == ["R1", "R0"]
    assert trend[-1].pass_rate == 0.75 and trend[-1].executed == 9
    assert run_trend([_run("nothing", 0, 0, 0, skipped=2)])[0].pass_rate is None


def test_defect_metrics_count_weeks_in_the_users_time_zone_and_skip_drafts() -> None:
    # 19:00 UTC on Sunday 29 Nov is 00:30 Monday 30 Nov in India: a different week.
    late_sunday = DefectRow("minor", "new", datetime(2026, 11, 29, 19, 0, tzinfo=UTC), None, 0)
    rows = [
        late_sunday,
        _defect("draft", "critical"),
        _defect("open", "critical"),
        _defect("closed", age=10, closed_after=2),
        _defect("closed", age=10, closed_after=4, reopens=1),
        _defect("rejected", age=3, closed_after=1),
        _defect("fixed"),
    ]
    m = defect_metrics(rows, now=NOW, tz=IST)
    assert m.total == 6 and m.active == 3
    assert m.active_by_severity == {"critical": 1, "major": 1, "minor": 1, "trivial": 0}
    assert "draft" not in m.by_status
    assert m.weekly[-1].week_start == date(2026, 11, 30) and len(m.weekly) == 8
    assert m.weekly[-1].opened == 4  # late Sunday (IST Monday), open, rejected, fixed
    assert m.median_days_to_close == 3.0  # closed only, not rejected
    assert (m.reopened, m.resolved, m.reopen_rate) == (1, 3, round(1 / 3, 4))
    utc = defect_metrics([late_sunday], now=NOW, tz=ZoneInfo("UTC"))
    assert utc.weekly[-1].opened == 0 and utc.weekly[-2].opened == 1


def _finding(title: str, score: int, verdict: str = "flaky") -> Finding:
    history = [exe(p, title=title) for p in [True, False] * 3]
    found = analyse(history)
    return replace(found, score=score, verdict=verdict)  # type: ignore[arg-type]


def test_flaky_ranking_takes_flaky_and_suspect_by_score() -> None:
    top = flaky_top(
        [
            _finding("b", 50),
            _finding("a", 80),
            _finding("c", 20, "suspect"),
            _finding("d", 0, "stable"),
        ]
    )
    assert [(f.title, f.score, f.verdict) for f in top] == [
        ("a", 80, "flaky"),
        ("b", 50, "flaky"),
        ("c", 20, "suspect"),
    ]


def test_insights_name_the_evidence_and_put_urgent_first() -> None:
    cases = case_metrics(
        [CaseRow("ready", "high", True, None), CaseRow("ready", "low", False, "passed")]
    )
    trend = run_trend([_run("R1", 2, 10, 0), _run("R2", 1, 7, 3)])
    defects = defect_metrics(
        [_defect("open", "critical"), _defect("open", reopens=1), _defect("fixed", reopens=1)],
        now=NOW,
        tz=IST,
    )
    found = insights(cases, trend, defects, flaky_top([_finding("Login", 64)]))
    assert [i.level for i in found][:2] == ["warning", "warning"]
    assert found[0].text == "1 critical defect(s) still open."
    assert found[1].text == "Pass rate fell from 100% to 70% in the latest run."
    assert found[1].reasons == ["R1 → R2"]
    texts = [i.text for i in found]
    assert "1 ready case(s) have never been run." in texts
    flaky = next(i for i in found if "flaky" in i.text)
    assert flaky.text == "'Login' looks flaky (score 64 of 100)."
    assert flaky.level == "warning" and flaky.reasons[0].startswith("Outcome changed")
    assert "100% of fixed defects were reopened." in texts
    assert "1 case(s) lack steps or expected results." in texts


def test_small_changes_raise_no_alarm_and_a_clean_project_says_so() -> None:
    cases = case_metrics([CaseRow("ready", "high", True, "passed")])
    trend = run_trend([_run("R1", 2, 10, 0), _run("R2", 1, 19, 1)])
    defects = defect_metrics([], now=NOW, tz=IST)
    found = insights(cases, trend, defects, [])
    assert [(i.level, i.text) for i in found] == [
        ("good", "No open critical defects and no warnings from the latest runs.")
    ]
    rise = insights(cases, run_trend([_run("a", 2, 1, 1), _run("b", 1, 1, 0)]), defects, [])
    assert rise[0].text == "Pass rate rose from 50% to 100% in the latest run."
    assert insights(case_metrics([]), [], defects, []) == []
