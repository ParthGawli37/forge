"""Playwright, forge-agent and JUnit/TestNG/Robot report imports and draft defect review over
HTTP (ADR 0024, 0036, 0038)."""

import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, File, Form, Response, UploadFile, status
from pydantic import BaseModel, Field

from forge_app.platform.auth.dependencies import DbSession
from forge_app.platform.ratelimit import RateLimiter
from forge_app.platform.workspaces.context import WorkspaceCtx
from testforge import agent_run_service, defect_service, playwright_service
from testforge.agentrun.report import MAX_BYTES as AGENT_MAX_BYTES
from testforge.playwright.report import MAX_BYTES

router = APIRouter(prefix="/w/{workspace_id}/projects/{project_id}", tags=["playwright"])
imports_by_user = RateLimiter(limit=10, window_seconds=60)


class ImportCounts(BaseModel):
    total: int
    passed: int
    failed: int
    blocked: int
    skipped: int


class ImportRead(BaseModel):
    test_run_id: uuid.UUID
    run_name: str
    created: bool
    counts: ImportCounts
    flaky: int
    failure_groups: int
    drafts_created: int
    already_proposed: int
    over_cap: int
    warnings: list[str]


ReportFile = Annotated[UploadFile, File(description="Playwright JSON report, at most 20 MB")]
ShortText = Annotated[str, Form(max_length=200)]


@router.post(
    "/imports/playwright",
    response_model=ImportRead,
    status_code=status.HTTP_201_CREATED,
    responses={200: {"model": ImportRead, "description": "This file was imported before"}},
)
async def import_playwright(
    ctx: WorkspaceCtx,
    db: DbSession,
    project_id: uuid.UUID,
    response: Response,
    file: ReportFile,
    run_name: ShortText = "",
    environment: ShortText = "",
    build_label: Annotated[str, Form(max_length=100)] = "",
) -> ImportRead:
    """Store the report as a completed test run and propose draft defects for its failures."""
    imports_by_user.hit(str(ctx.user.id))
    data = await file.read(MAX_BYTES + 1)
    outcome = await playwright_service.import_report(
        db,
        ctx.workspace_id,
        project_id,
        ctx.user.id,
        data,
        run_name=run_name,
        environment=environment,
        build_label=build_label,
    )
    return _import_read(outcome, response)


XunitFile = Annotated[
    UploadFile,
    File(
        description="JUnit XML, TestNG testng-results.xml or Robot Framework output.xml, "
        "or a ZIP of them (20 MB)"
    ),
]


@router.post(
    "/imports/xunit",
    response_model=ImportRead,
    status_code=status.HTTP_201_CREATED,
    responses={200: {"model": ImportRead, "description": "This file was imported before"}},
)
async def import_xunit(
    ctx: WorkspaceCtx,
    db: DbSession,
    project_id: uuid.UUID,
    response: Response,
    file: XunitFile,
    run_name: ShortText = "",
    environment: ShortText = "",
    build_label: Annotated[str, Form(max_length=100)] = "",
) -> ImportRead:
    """Results from Java and Python tools (Maven, Gradle, pytest, TestNG, Robot Framework)
    become a completed test run; each distinct failure becomes a draft defect."""
    imports_by_user.hit(str(ctx.user.id))
    data = await file.read(MAX_BYTES + 1)
    outcome = await playwright_service.import_report(
        db,
        ctx.workspace_id,
        project_id,
        ctx.user.id,
        data,
        run_name=run_name,
        environment=environment,
        build_label=build_label,
        kind="xunit",
    )
    return _import_read(outcome, response)


AgentFile = Annotated[
    UploadFile,
    File(description="forge-agent report.json, or a ZIP of run folders with screenshots (20 MB)"),
]


@router.post(
    "/imports/forge-agent",
    response_model=ImportRead,
    status_code=status.HTTP_201_CREATED,
    responses={200: {"model": ImportRead, "description": "This file was imported before"}},
)
async def import_forge_agent(
    ctx: WorkspaceCtx,
    db: DbSession,
    project_id: uuid.UUID,
    response: Response,
    file: AgentFile,
    run_name: ShortText = "",
    environment: ShortText = "",
    build_label: Annotated[str, Form(max_length=100)] = "",
) -> ImportRead:
    """Store forge-agent runs as a completed test run; failures become draft defects with
    the failing step's screenshot and page evidence attached."""
    imports_by_user.hit(str(ctx.user.id))
    data = await file.read(AGENT_MAX_BYTES + 1)
    outcome = await agent_run_service.import_runs(
        db,
        ctx.workspace_id,
        project_id,
        ctx.user.id,
        data,
        run_name=run_name,
        environment=environment,
        build_label=build_label,
    )
    return _import_read(outcome, response)


def _import_read(outcome: playwright_service.ImportOutcome, response: Response) -> ImportRead:
    if not outcome.created:
        response.status_code = status.HTTP_200_OK
    c = outcome.counts
    return ImportRead(
        test_run_id=outcome.run.id,
        run_name=outcome.run.name,
        created=outcome.created,
        counts=ImportCounts(
            total=sum(c.values()),
            passed=c["passed"],
            failed=c["failed"],
            blocked=c["blocked"],
            skipped=c["skipped"],
        ),
        flaky=outcome.run.flaky,
        failure_groups=outcome.failure_groups,
        drafts_created=outcome.drafts_created,
        already_proposed=outcome.already_proposed,
        over_cap=outcome.over_cap,
        warnings=outcome.warnings,
    )


class DecisionItemBody(BaseModel):
    id: uuid.UUID
    decision: Literal["approve", "reject", "merge"]
    merge_into: uuid.UUID | None = None


class DecisionBody(BaseModel):
    items: list[DecisionItemBody] = Field(min_length=1, max_length=200)


class DecisionRead(BaseModel):
    approved: list[str]
    rejected: list[str]
    merged: list[str]


@router.post("/defects/drafts/decision", response_model=DecisionRead)
async def decide_drafts(
    ctx: WorkspaceCtx, db: DbSession, project_id: uuid.UUID, body: DecisionBody
) -> DecisionRead:
    """Approve, reject or merge draft defects in one go; nothing changes if any item fails."""
    outcome = await playwright_service.decide_drafts(
        db,
        ctx.workspace_id,
        project_id,
        ctx.user.id,
        [playwright_service.DecisionItem(i.id, i.decision, i.merge_into) for i in body.items],
    )
    return DecisionRead(
        approved=[defect_service.label(d) for d in outcome.approved],
        rejected=[defect_service.label(d) for d in outcome.rejected],
        merged=[defect_service.label(d) for d in outcome.merged],
    )
