"""Project reports and the workspace overview over HTTP (ADR 0026)."""

import uuid
from datetime import date, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Query, Response
from pydantic import BaseModel

from forge_app import limits
from forge_app.platform.auth.dependencies import DbSession
from forge_app.platform.workspaces.context import WorkspaceCtx
from forge_core.activity import service as activity
from testforge import report_service
from testforge.reports.export import REPORT_FORMATS

router = APIRouter(prefix="/w/{workspace_id}", tags=["reports"])
ReportFormat = Literal["xlsx", "pdf", "docx"]
Tz = Annotated[str, Query(max_length=64)]


class CaseMetricsRead(BaseModel):
    active: int
    ready: int
    draft: int
    complete: int
    readiness: float | None
    by_priority: dict[str, int]
    never_executed_ready: int
    last_results: dict[str, int]


class TrendPointRead(BaseModel):
    name: str
    source: str
    finished: datetime
    pass_rate: float | None
    executed: int
    failed: int


class WeekPointRead(BaseModel):
    week_start: date
    opened: int
    closed: int


class DefectMetricsRead(BaseModel):
    total: int
    active: int
    active_by_severity: dict[str, int]
    by_status: dict[str, int]
    weekly: list[WeekPointRead]
    median_days_to_close: float | None
    reopened: int
    resolved: int
    reopen_rate: float | None


class FlakyTestRead(BaseModel):
    title: str
    browser: str
    score: int
    verdict: str
    reasons: list[str]


class InsightRead(BaseModel):
    level: Literal["warning", "info", "good"]
    text: str
    reasons: list[str]


class ProjectReportRead(BaseModel):
    project_id: uuid.UUID
    project_name: str
    generated_at: datetime
    cases: CaseMetricsRead
    open_runs: int
    trend: list[TrendPointRead]
    defects: DefectMetricsRead
    flaky: list[FlakyTestRead]
    insights: list[InsightRead]


class ProjectOverviewRead(BaseModel):
    project_id: uuid.UUID
    name: str
    active_cases: int
    ready_cases: int
    active_defects: int
    critical_defects: int
    last_pass_rate: float | None
    last_run_at: datetime | None
    flaky_tests: int


@router.get("/projects/{project_id}/report")
async def get_report(
    ctx: WorkspaceCtx, db: DbSession, project_id: uuid.UUID, tz: Tz = "UTC"
) -> ProjectReportRead:
    r = await report_service.project_report(db, ctx.workspace_id, project_id, tz=activity.zone(tz))
    c, d = r.cases, r.defects
    return ProjectReportRead(
        project_id=r.project.id,
        project_name=r.project.name,
        generated_at=r.generated_at,
        cases=CaseMetricsRead(
            active=c.active,
            ready=c.ready,
            draft=c.draft,
            complete=c.complete,
            readiness=c.readiness,
            by_priority=c.by_priority,
            never_executed_ready=c.never_executed_ready,
            last_results=c.last_results,
        ),
        open_runs=r.open_runs,
        trend=[TrendPointRead(**vars(p)) for p in r.trend],
        defects=DefectMetricsRead(
            total=d.total,
            active=d.active,
            active_by_severity=d.active_by_severity,
            by_status=d.by_status,
            weekly=[WeekPointRead(**vars(w)) for w in d.weekly],
            median_days_to_close=d.median_days_to_close,
            reopened=d.reopened,
            resolved=d.resolved,
            reopen_rate=d.reopen_rate,
        ),
        flaky=[FlakyTestRead(**vars(f)) for f in r.flaky],
        insights=[InsightRead(level=i.level, text=i.text, reasons=i.reasons) for i in r.insights],
    )


@router.get(
    "/projects/{project_id}/report/export",
    response_class=Response,
    responses={200: {"content": {"application/octet-stream": {}}, "description": "The file"}},
)
async def export_report(
    ctx: WorkspaceCtx,
    db: DbSession,
    project_id: uuid.UUID,
    format: ReportFormat = "xlsx",
    tz: Tz = "UTC",
) -> Response:
    limits.exports_by_user.hit(str(ctx.user.id))
    exported = await report_service.export_report(
        db, ctx.workspace_id, project_id, fmt=format, tz=activity.zone(tz)
    )
    return Response(
        content=exported.content,
        media_type=REPORT_FORMATS[format],
        headers={
            "Content-Disposition": f'attachment; filename="{exported.filename}"',
            "Cache-Control": "no-store",
        },
    )


@router.get("/reports/overview")
async def get_overview(ctx: WorkspaceCtx, db: DbSession) -> list[ProjectOverviewRead]:
    rows = await report_service.overview(db, ctx.workspace_id)
    return [ProjectOverviewRead(**vars(r)) for r in rows]
