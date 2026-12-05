"""Project reports and the workspace overview, built from stored data (ADR 0026).

Queries load narrow rows (no step text except for the completeness check) and hand them to the
pure functions in ``testforge.reports.metrics``. Every query is scoped by workspace, and RLS
applies too.
"""

import re
import uuid
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.ext.asyncio import AsyncSession

from testforge.defects.lifecycle import ACTIVE
from testforge.models import (
    Defect,
    DefectSeverity,
    Project,
    ResultStatus,
    TestCase,
    TestCaseStatus,
    TestResult,
    TestRun,
    TestRunStatus,
)
from testforge.progress import is_complete
from testforge.reports import export as report_export
from testforge.reports.metrics import (
    TREND_RUNS,
    CaseMetrics,
    CaseRow,
    DefectMetrics,
    DefectRow,
    FlakyTest,
    Insight,
    RunRow,
    TrendPoint,
    case_metrics,
    defect_metrics,
    flaky_top,
    insights,
    run_trend,
)
from testforge.service import get_project

FLAKY_WINDOW_RUNS = 20


@dataclass(frozen=True)
class ProjectReport:
    project: Project
    generated_at: datetime
    cases: CaseMetrics
    open_runs: int
    trend: list[TrendPoint]
    defects: DefectMetrics
    flaky: list[FlakyTest]
    insights: list[Insight]


async def _case_rows(db: AsyncSession, ws: uuid.UUID, project_id: uuid.UUID) -> list[CaseRow]:
    cases = (
        await db.execute(
            select(TestCase.id, TestCase.status, TestCase.priority, TestCase.steps).where(
                TestCase.workspace_id == ws, TestCase.project_id == project_id
            )
        )
    ).all()
    # Latest executed result per case (any run in this project). DISTINCT ON keeps one row.
    latest = await db.execute(
        select(TestResult.test_case_id, TestResult.status)
        .join(TestRun, (TestRun.id == TestResult.run_id) & (TestRun.workspace_id == ws))
        .where(
            TestResult.workspace_id == ws,
            TestRun.project_id == project_id,
            TestResult.test_case_id.is_not(None),
            TestResult.status != ResultStatus.UNTESTED,
        )
        .ext(distinct_on(TestResult.test_case_id))
        .order_by(
            TestResult.test_case_id,
            TestResult.executed_at.desc().nulls_last(),
            TestResult.id,
        )
    )
    last = {case_id: str(status) for case_id, status in latest}
    return [
        CaseRow(str(status), str(priority), is_complete(steps), last.get(case_id))
        for case_id, status, priority, steps in cases
    ]


async def _run_rows(db: AsyncSession, ws: uuid.UUID, project_id: uuid.UUID) -> list[RunRow]:
    finished = func.coalesce(TestRun.completed_at, TestRun.created_at)
    runs = (
        await db.execute(
            select(TestRun.id, TestRun.name, TestRun.source, finished)
            .where(
                TestRun.workspace_id == ws,
                TestRun.project_id == project_id,
                TestRun.status == TestRunStatus.COMPLETED,
            )
            .order_by(finished.desc(), TestRun.id)
            .limit(TREND_RUNS)
        )
    ).all()
    if not runs:
        return []
    counts: dict[uuid.UUID, Counter[str]] = defaultdict(Counter)
    for run_id, status, n in await db.execute(
        select(TestResult.run_id, TestResult.status, func.count())
        .where(TestResult.workspace_id == ws, TestResult.run_id.in_([r[0] for r in runs]))
        .group_by(TestResult.run_id, TestResult.status)
    ):
        counts[run_id][str(status)] = int(n)
    return [
        RunRow(
            name=name,
            source=source,
            finished=done,
            passed=counts[run_id]["passed"],
            failed=counts[run_id]["failed"],
            blocked=counts[run_id]["blocked"],
            skipped=counts[run_id]["skipped"],
            untested=counts[run_id]["untested"],
        )
        for run_id, name, source, done in runs
    ]


async def _flaky_titles(db: AsyncSession, ws: uuid.UUID, project_id: uuid.UUID) -> list[str]:
    recent = (
        select(TestRun.id)
        .where(TestRun.workspace_id == ws, TestRun.project_id == project_id)
        .order_by(TestRun.created_at.desc())
        .limit(FLAKY_WINDOW_RUNS)
        .scalar_subquery()
    )
    rows = await db.scalars(
        select(TestResult.title).where(
            TestResult.workspace_id == ws, TestResult.flaky.is_(True), TestResult.run_id.in_(recent)
        )
    )
    return list(rows)


async def project_report(
    db: AsyncSession, workspace_id: uuid.UUID, project_id: uuid.UUID, *, tz: ZoneInfo
) -> ProjectReport:
    project = await get_project(db, workspace_id, project_id)
    now = datetime.now(tz)
    cases = case_metrics(await _case_rows(db, workspace_id, project_id))
    trend = run_trend(await _run_rows(db, workspace_id, project_id))
    defect_rows = [
        DefectRow(str(sev), str(st), created, closed, reopens)
        for sev, st, created, closed, reopens in await db.execute(
            select(
                Defect.severity,
                Defect.status,
                Defect.created_at,
                Defect.closed_at,
                Defect.reopen_count,
            ).where(Defect.workspace_id == workspace_id, Defect.project_id == project_id)
        )
    ]
    defects = defect_metrics(defect_rows, now=now, tz=tz)
    flaky = flaky_top(await _flaky_titles(db, workspace_id, project_id))
    open_runs = await db.scalar(
        select(func.count()).where(
            TestRun.workspace_id == workspace_id,
            TestRun.project_id == project_id,
            TestRun.status == TestRunStatus.OPEN,
        )
    )
    return ProjectReport(
        project=project,
        generated_at=now,
        cases=cases,
        open_runs=int(open_runs or 0),
        trend=trend,
        defects=defects,
        flaky=flaky,
        insights=insights(cases, trend, defects, flaky),
    )


@dataclass(frozen=True)
class ProjectOverview:
    project_id: uuid.UUID
    name: str
    active_cases: int
    ready_cases: int
    active_defects: int
    critical_defects: int
    last_pass_rate: float | None
    last_run_at: datetime | None


async def overview(db: AsyncSession, workspace_id: uuid.UUID) -> list[ProjectOverview]:
    """One row per project with headline counts, for the dashboard."""
    ws = workspace_id
    projects = (
        await db.execute(
            select(Project.id, Project.name)
            .where(Project.workspace_id == ws)
            .order_by(Project.name)
        )
    ).all()
    cases: dict[uuid.UUID, Counter[str]] = defaultdict(Counter)
    for pid, case_status, n in await db.execute(
        select(TestCase.project_id, TestCase.status, func.count())
        .where(TestCase.workspace_id == ws)
        .group_by(TestCase.project_id, TestCase.status)
    ):
        cases[pid][str(case_status)] = int(n)
    defects: dict[uuid.UUID, Counter[str]] = defaultdict(Counter)
    for pid, sev, n in await db.execute(
        select(Defect.project_id, Defect.severity, func.count())
        .where(Defect.workspace_id == ws, Defect.status.in_(list(ACTIVE)))
        .group_by(Defect.project_id, Defect.severity)
    ):
        defects[pid][str(sev)] = int(n)
    # Latest completed run per project, then its counts.
    finished = func.coalesce(TestRun.completed_at, TestRun.created_at)
    last_runs = {
        pid: (run_id, done)
        for pid, run_id, done in await db.execute(
            select(TestRun.project_id, TestRun.id, finished)
            .where(TestRun.workspace_id == ws, TestRun.status == TestRunStatus.COMPLETED)
            .ext(distinct_on(TestRun.project_id))
            .order_by(TestRun.project_id, finished.desc(), TestRun.id)
        )
    }
    rates: dict[uuid.UUID, Counter[str]] = defaultdict(Counter)
    if last_runs:
        for run_id, result_status, n in await db.execute(
            select(TestResult.run_id, TestResult.status, func.count())
            .where(
                TestResult.workspace_id == ws,
                TestResult.run_id.in_([r for r, _ in last_runs.values()]),
            )
            .group_by(TestResult.run_id, TestResult.status)
        ):
            rates[run_id][str(result_status)] = int(n)

    def pass_rate(pid: uuid.UUID) -> float | None:
        if pid not in last_runs:
            return None
        c = rates[last_runs[pid][0]]
        ran = c["passed"] + c["failed"] + c["blocked"]
        return round(c["passed"] / ran, 4) if ran else None

    return [
        ProjectOverview(
            project_id=pid,
            name=name,
            active_cases=sum(cases[pid].values()) - cases[pid][TestCaseStatus.DEPRECATED],
            ready_cases=cases[pid][TestCaseStatus.READY],
            active_defects=sum(defects[pid].values()),
            critical_defects=defects[pid][DefectSeverity.CRITICAL],
            last_pass_rate=pass_rate(pid),
            last_run_at=last_runs[pid][1] if pid in last_runs else None,
        )
        for pid, name in projects
    ]


@dataclass(frozen=True)
class ReportFile:
    content: bytes
    filename: str


def _slug(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "-", text).strip("-")[:60] or "project"


async def export_report(
    db: AsyncSession, workspace_id: uuid.UUID, project_id: uuid.UUID, *, fmt: str, tz: ZoneInfo
) -> ReportFile:
    report = await project_report(db, workspace_id, project_id, tz=tz)
    content = report_export.render(report, fmt)
    stamp = report.generated_at.strftime("%Y-%m-%d")
    return ReportFile(content, f"{_slug(report.project.name)}-report-{stamp}.{fmt}")
