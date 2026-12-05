"""Test runs over HTTP: start a run, record pass/fail/blocked/skipped, complete or reopen."""

import uuid
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Response, status
from pydantic import BaseModel, ConfigDict, Field

from forge_app.platform.auth.dependencies import DbSession
from forge_app.platform.workspaces.context import WorkspaceCtx
from testforge import execution
from testforge.models import Priority, ResultStatus, TestCaseStatus, TestRunStatus

router = APIRouter(prefix="/w/{workspace_id}", tags=["test runs"])


class CountsRead(BaseModel):
    total: int
    untested: int
    passed: int
    failed: int
    blocked: int
    skipped: int
    executed: int
    pass_rate: float | None


class TestRunRead(BaseModel):
    __test__ = False
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    project_id: uuid.UUID
    name: str
    environment: str
    status: TestRunStatus
    created_by: uuid.UUID | None
    created_at: datetime
    completed_at: datetime | None
    source: str
    tool_version: str
    build_label: str
    duration_ms: int | None
    flaky: int


class TestRunSummaryRead(TestRunRead):
    counts: CountsRead


class StepRead(BaseModel):
    id: str
    action: str
    expected: str


class TestResultRead(BaseModel):
    __test__ = False
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    test_case_id: uuid.UUID | None
    position: int
    title: str
    preconditions: str
    steps: list[StepRead]
    priority: Priority
    suite_name: str
    status: ResultStatus
    step_results: dict[str, str]
    note: str
    executed_by: uuid.UUID | None
    executed_at: datetime | None
    location: str
    browser: str
    duration_ms: int | None
    retries: int
    flaky: bool
    attachments: list[dict[str, str]]


class TestRunDetailRead(TestRunSummaryRead):
    results: list[TestResultRead]


class TestRunCreate(BaseModel):
    __test__ = False
    name: str = Field(min_length=1, max_length=200)
    environment: str = Field(default="", max_length=200)
    case_ids: list[uuid.UUID] | None = Field(default=None, max_length=2000)
    suite_id: uuid.UUID | None = None
    statuses: list[TestCaseStatus] = Field(default=[TestCaseStatus.READY], min_length=1)


class TestRunUpdate(BaseModel):
    __test__ = False
    name: str | None = Field(default=None, min_length=1, max_length=200)
    environment: str | None = Field(default=None, max_length=200)


class ResultUpdate(BaseModel):
    status: ResultStatus
    note: str | None = Field(default=None, max_length=5000)
    step_results: dict[str, str] | None = Field(default=None, max_length=100)


def _counts(c: execution.RunCounts) -> CountsRead:
    return CountsRead(
        total=c.total,
        untested=c.untested,
        passed=c.passed,
        failed=c.failed,
        blocked=c.blocked,
        skipped=c.skipped,
        executed=c.executed,
        pass_rate=c.pass_rate,
    )


def _result(r: Any) -> TestResultRead:
    data = TestResultRead.model_validate(r).model_dump()
    data["steps"] = [
        StepRead(id=str(s.get("id", "")), action=str(s.get("action", "")),
                 expected=str(s.get("expected", "")))
        for s in r.steps
    ]  # fmt: skip
    return TestResultRead(**data)


def _detail(d: execution.RunDetail) -> TestRunDetailRead:
    return TestRunDetailRead(
        **TestRunRead.model_validate(d.run).model_dump(),
        counts=_counts(d.counts),
        results=[_result(r) for r in d.results],
    )


@router.get("/projects/{project_id}/test-runs", response_model=list[TestRunSummaryRead])
async def list_test_runs(
    ctx: WorkspaceCtx, db: DbSession, project_id: uuid.UUID
) -> list[TestRunSummaryRead]:
    rows = await execution.list_test_runs(db, ctx.workspace_id, project_id)
    return [
        TestRunSummaryRead(
            **TestRunRead.model_validate(s.run).model_dump(), counts=_counts(s.counts)
        )
        for s in rows
    ]


@router.post(
    "/projects/{project_id}/test-runs",
    response_model=TestRunDetailRead,
    status_code=status.HTTP_201_CREATED,
)
async def create_test_run(
    ctx: WorkspaceCtx, db: DbSession, project_id: uuid.UUID, body: TestRunCreate
) -> TestRunDetailRead:
    detail = await execution.create_test_run(
        db, ctx.workspace_id, project_id, ctx.user.id, **body.model_dump()
    )
    return _detail(detail)


@router.get("/test-runs/{test_run_id}", response_model=TestRunDetailRead)
async def get_test_run(
    ctx: WorkspaceCtx, db: DbSession, test_run_id: uuid.UUID
) -> TestRunDetailRead:
    return _detail(await execution.get_test_run(db, ctx.workspace_id, test_run_id))


@router.patch("/test-runs/{test_run_id}", response_model=TestRunDetailRead)
async def update_test_run(
    ctx: WorkspaceCtx, db: DbSession, test_run_id: uuid.UUID, body: TestRunUpdate
) -> TestRunDetailRead:
    detail = await execution.update_test_run(
        db, ctx.workspace_id, test_run_id, **body.model_dump(exclude_unset=True)
    )
    return _detail(detail)


@router.delete("/test-runs/{test_run_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_test_run(ctx: WorkspaceCtx, db: DbSession, test_run_id: uuid.UUID) -> Response:
    await execution.delete_test_run(db, ctx.workspace_id, test_run_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.patch("/test-runs/{test_run_id}/results/{result_id}", response_model=TestResultRead)
async def record_result(
    ctx: WorkspaceCtx,
    db: DbSession,
    test_run_id: uuid.UUID,
    result_id: uuid.UUID,
    body: ResultUpdate,
) -> TestResultRead:
    result = await execution.record_result(
        db, ctx.workspace_id, test_run_id, result_id, ctx.user.id, **body.model_dump()
    )
    return _result(result)


@router.post("/test-runs/{test_run_id}/complete", response_model=TestRunDetailRead)
async def complete_test_run(
    ctx: WorkspaceCtx, db: DbSession, test_run_id: uuid.UUID
) -> TestRunDetailRead:
    return _detail(
        await execution.set_run_status(
            db, ctx.workspace_id, test_run_id, ctx.user.id, complete=True
        )
    )


@router.post("/test-runs/{test_run_id}/reopen", response_model=TestRunDetailRead)
async def reopen_test_run(
    ctx: WorkspaceCtx, db: DbSession, test_run_id: uuid.UUID
) -> TestRunDetailRead:
    return _detail(
        await execution.set_run_status(
            db, ctx.workspace_id, test_run_id, ctx.user.id, complete=False
        )
    )
