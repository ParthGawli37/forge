"""Report metrics as pure functions over plain rows, so they are easy to test and explain.

Every number comes from stored data; nothing is estimated. Draft defects (not yet approved)
are left out everywhere, and deprecated test cases are left out of case counts.
"""

import statistics
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Literal
from zoneinfo import ZoneInfo

from testforge.defects.lifecycle import ACTIVE
from testforge.flakiness.detection import Finding
from testforge.models import DefectSeverity, DefectStatus, Priority, TestCaseStatus

TREND_RUNS = 10
WEEKS = 8
FLAKY_TOP = 5
_SEVERITY_ORDER = [s.value for s in DefectSeverity][::-1]  # critical first
_PRIORITY_ORDER = [p.value for p in Priority][::-1]


@dataclass(frozen=True)
class CaseRow:
    status: str
    priority: str
    complete: bool  # has steps and every step has an expected result
    last_result: str | None  # latest executed result for this case, if any


@dataclass(frozen=True)
class RunRow:
    name: str
    source: str
    finished: datetime
    passed: int
    failed: int
    blocked: int
    skipped: int
    untested: int

    @property
    def pass_rate(self) -> float | None:
        ran = self.passed + self.failed + self.blocked
        return round(self.passed / ran, 4) if ran else None


@dataclass(frozen=True)
class DefectRow:
    severity: str
    status: str
    created_at: datetime
    closed_at: datetime | None
    reopen_count: int


@dataclass(frozen=True)
class CaseMetrics:
    active: int
    ready: int
    draft: int
    complete: int
    by_priority: dict[str, int]
    never_executed_ready: int
    last_results: dict[str, int]  # latest result per active case: passed/failed/blocked/...

    @property
    def readiness(self) -> float | None:
        return round(self.ready / self.active, 4) if self.active else None


def case_metrics(rows: Sequence[CaseRow]) -> CaseMetrics:
    active = [r for r in rows if r.status != TestCaseStatus.DEPRECATED]
    prio = Counter(r.priority for r in active)
    last = Counter(r.last_result or "not_run" for r in active)
    return CaseMetrics(
        active=len(active),
        ready=sum(r.status == TestCaseStatus.READY for r in active),
        draft=sum(r.status == TestCaseStatus.DRAFT for r in active),
        complete=sum(r.complete for r in active),
        by_priority={p: prio.get(p, 0) for p in _PRIORITY_ORDER},
        never_executed_ready=sum(
            r.status == TestCaseStatus.READY and r.last_result is None for r in active
        ),
        last_results=dict(sorted(last.items())),
    )


@dataclass(frozen=True)
class TrendPoint:
    name: str
    source: str
    finished: datetime
    pass_rate: float | None
    executed: int
    failed: int


def run_trend(runs: Sequence[RunRow]) -> list[TrendPoint]:
    """The last completed runs, oldest first, so a chart reads left to right."""
    latest = sorted(runs, key=lambda r: r.finished)[-TREND_RUNS:]
    return [
        TrendPoint(
            name=r.name,
            source=r.source,
            finished=r.finished,
            pass_rate=r.pass_rate,
            executed=r.passed + r.failed + r.blocked + r.skipped,
            failed=r.failed,
        )
        for r in latest
    ]


@dataclass(frozen=True)
class WeekPoint:
    week_start: date
    opened: int
    closed: int


@dataclass(frozen=True)
class DefectMetrics:
    total: int
    active: int
    active_by_severity: dict[str, int]
    by_status: dict[str, int]
    weekly: list[WeekPoint]
    median_days_to_close: float | None
    reopened: int
    resolved: int

    @property
    def reopen_rate(self) -> float | None:
        """Share of defects that were ever fixed and then reopened, among those resolved."""
        return round(self.reopened / self.resolved, 4) if self.resolved else None


def _week(d: datetime, tz: ZoneInfo) -> date:
    local = d.astimezone(tz).date()
    return local - timedelta(days=local.weekday())  # Monday


def defect_metrics(rows: Sequence[DefectRow], *, now: datetime, tz: ZoneInfo) -> DefectMetrics:
    real = [r for r in rows if r.status != DefectStatus.DRAFT]
    active = [r for r in real if r.status in ACTIVE]
    sev = Counter(r.severity for r in active)
    first_week = _week(now, tz) - timedelta(weeks=WEEKS - 1)
    weeks = [first_week + timedelta(weeks=i) for i in range(WEEKS)]
    opened = Counter(_week(r.created_at, tz) for r in real)
    closed = Counter(_week(r.closed_at, tz) for r in real if r.closed_at)
    durations = [
        (r.closed_at - r.created_at).total_seconds() / 86400
        for r in real
        if r.status == DefectStatus.CLOSED and r.closed_at
    ]
    # "Ever fixed": fixed now, verified or closed after a fix, or reopened after one.
    fixed_states = {DefectStatus.FIXED, DefectStatus.VERIFIED, DefectStatus.CLOSED}
    ever_fixed = [r for r in real if r.status in fixed_states or r.reopen_count > 0]
    return DefectMetrics(
        total=len(real),
        active=len(active),
        active_by_severity={s: sev.get(s, 0) for s in _SEVERITY_ORDER},
        by_status={s.value: c for s in DefectStatus if (c := sum(r.status == s for r in real))},
        weekly=[WeekPoint(w, opened.get(w, 0), closed.get(w, 0)) for w in weeks],
        median_days_to_close=round(statistics.median(durations), 1) if durations else None,
        reopened=sum(r.reopen_count > 0 for r in real),
        resolved=len(ever_fixed),
    )


@dataclass(frozen=True)
class FlakyTest:
    title: str
    browser: str
    score: int
    verdict: str
    reasons: list[str] = field(default_factory=list)


def flaky_top(findings: Sequence[Finding]) -> list[FlakyTest]:
    """The highest-scoring flaky and suspect tests from the detector (ADR 0029)."""
    ranked = [f for f in findings if f.verdict in ("flaky", "suspect")]
    ranked.sort(key=lambda f: (-f.score, f.title, f.browser))
    return [
        FlakyTest(f.title, f.browser, f.score, f.verdict, f.reasons) for f in ranked[:FLAKY_TOP]
    ]


@dataclass(frozen=True)
class Insight:
    level: Literal["warning", "info", "good"]
    text: str
    reasons: list[str] = field(default_factory=list)


def _pct(x: float) -> str:
    return f"{round(x * 100)}%"


def insights(
    cases: CaseMetrics,
    trend: Sequence[TrendPoint],
    defects: DefectMetrics,
    flaky: Sequence[FlakyTest],
) -> list[Insight]:
    """Plain-language findings from fixed rules, most urgent first. Each names its evidence."""
    out: list[Insight] = []
    critical = defects.active_by_severity.get(DefectSeverity.CRITICAL, 0)
    if critical:
        out.append(
            Insight(
                "warning",
                f"{critical} critical defect(s) still open.",
                ["severity = critical", "status is new, open, in progress or fixed"],
            )
        )
    rates = [(p.name, p.pass_rate) for p in trend if p.pass_rate is not None]
    if len(rates) >= 2:
        (prev_name, prev), (last_name, last) = rates[-2], rates[-1]
        change = f"from {_pct(prev)} to {_pct(last)} in the latest run."
        if prev - last >= 0.1:
            out.append(
                Insight("warning", f"Pass rate fell {change}", [f"{prev_name} → {last_name}"])
            )
        elif last - prev >= 0.1:
            out.append(Insight("good", f"Pass rate rose {change}", [f"{prev_name} → {last_name}"]))
    if cases.never_executed_ready:
        out.append(
            Insight(
                "info",
                f"{cases.never_executed_ready} ready case(s) have never been run.",
                ["status = ready", "no executed result in any run"],
            )
        )
    worst = next((f for f in flaky if f.verdict == "flaky"), None)
    if worst:
        where = f" on {worst.browser}" if worst.browser else ""
        out.append(
            Insight(
                "warning",
                f"'{worst.title}'{where} looks flaky (score {worst.score} of 100).",
                worst.reasons[:2],
            )
        )
    rate = defects.reopen_rate
    if rate is not None and defects.reopened >= 2 and rate >= 0.2:
        out.append(
            Insight(
                "warning",
                f"{_pct(rate)} of fixed defects were reopened.",
                ["reopened after a fix", f"{defects.reopened} of {defects.resolved}"],
            )
        )
    if cases.active and cases.complete < cases.active:
        missing = cases.active - cases.complete
        out.append(
            Insight(
                "info",
                f"{missing} case(s) lack steps or expected results.",
                ["every step needs an expected result"],
            )
        )
    if not out and cases.active:
        out.append(
            Insight("good", "No open critical defects and no warnings from the latest runs.", [])
        )
    return out
