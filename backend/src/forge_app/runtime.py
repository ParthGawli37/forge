"""The agent runtime over HTTP: start a planned task, review it, approve or reject the step
that writes, and read the audit trail. Composition of tools and methods happens here."""

import uuid
from collections.abc import Mapping
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncSession

from forge_app.platform.auth.dependencies import DbSession
from forge_app.platform.workspaces.context import WorkspaceContext, WorkspaceCtx
from forge_core.conversation.service import RunStarter
from forge_core.errors import DomainError
from forge_core.runtime import Planner, ToolEnv
from forge_core.runtime import service as runs
from testforge.agent import SqlTestforgeWriter, testforge_methods, testforge_tools
from testforge.agent.writer import SERVICE as WRITER
from testforge.assistant import SqlTestforgeReader
from testforge.assistant.reader import SERVICE as READER

router = APIRouter(prefix="/w/{workspace_id}", tags=["runs"])


def build_planner() -> Planner:
    return Planner(testforge_tools(), testforge_methods())


def get_planner(request: Request) -> Planner:
    planner: Planner = request.app.state.planner
    return planner


PlannerDep = Annotated[Planner, Depends(get_planner)]


def tool_env(db: AsyncSession, ctx: WorkspaceContext) -> ToolEnv:
    return ToolEnv(
        workspace_id=ctx.workspace_id,
        user_id=ctx.user.id,
        services={
            READER: SqlTestforgeReader(db, ctx.workspace_id),
            WRITER: SqlTestforgeWriter(db, ctx.workspace_id, ctx.user.id),
        },
    )


def run_starter(db: AsyncSession, ctx: WorkspaceContext, planner: Planner) -> RunStarter:
    """Lets the assistant start runs: the reply says whether approval is needed."""

    async def start(task: str, params: Mapping[str, object]) -> str:
        try:
            detail = await runs.start_run(db, planner, tool_env(db, ctx), task=task, params=params)
        except DomainError as exc:
            return f"I couldn't plan that: {exc.message}"
        run = detail.run
        if run.status == "awaiting_approval":
            return "It's waiting for your approval on the Runs page. Nothing is saved until then."
        if run.status == "failed":
            return f"The run stopped: {run.error}"
        return "Done."

    return start


class TaskRead(BaseModel):
    task: str
    description: str


class RunCreate(BaseModel):
    task: str = Field(min_length=1, max_length=60)
    params: dict[str, Any] = Field(max_length=20)


class RunRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    task: str
    title: str
    status: str
    error: str | None
    created_at: datetime
    updated_at: datetime


class StepRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    ordinal: int
    tool: str
    why: str
    writes: bool
    status: str
    summary: str | None


class ApprovalRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    preview: str
    status: str
    decided_by: uuid.UUID | None
    decided_at: datetime | None


class AuditRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    action: str
    actor_id: uuid.UUID | None
    details: dict[str, Any]
    created_at: datetime


class RunDetailRead(RunRead):
    params: dict[str, Any]
    steps: list[StepRead]
    approvals: list[ApprovalRead]
    audit: list[AuditRead]


async def _detail(db: AsyncSession, detail: runs.RunDetail) -> RunDetailRead:
    events = await runs.audit_log(db, detail.run.workspace_id, detail.run.id)
    return RunDetailRead(
        **RunRead.model_validate(detail.run).model_dump(),
        params=detail.run.params,
        steps=[StepRead.model_validate(s) for s in detail.steps],
        approvals=[ApprovalRead.model_validate(a) for a in detail.approvals],
        audit=[AuditRead.model_validate(e) for e in events],
    )


@router.get("/runs/tasks", response_model=list[TaskRead])
async def list_tasks(_: WorkspaceCtx, planner: PlannerDep) -> list[TaskRead]:
    return [TaskRead(task=m.task, description=m.description) for m in planner.methods.values()]


@router.get("/runs", response_model=list[RunRead])
async def list_runs(ctx: WorkspaceCtx, db: DbSession) -> list[RunRead]:
    return [RunRead.model_validate(r) for r in await runs.list_runs(db, ctx.workspace_id)]


@router.post("/runs", response_model=RunDetailRead, status_code=status.HTTP_201_CREATED)
async def start_run(
    body: RunCreate, ctx: WorkspaceCtx, db: DbSession, planner: PlannerDep
) -> RunDetailRead:
    detail = await runs.start_run(
        db, planner, tool_env(db, ctx), task=body.task, params=body.params
    )
    return await _detail(db, detail)


@router.get("/runs/{run_id}", response_model=RunDetailRead)
async def get_run(run_id: uuid.UUID, ctx: WorkspaceCtx, db: DbSession) -> RunDetailRead:
    return await _detail(db, await runs.get_run(db, ctx.workspace_id, run_id))


@router.post("/runs/{run_id}/approve", response_model=RunDetailRead)
async def approve(
    run_id: uuid.UUID, ctx: WorkspaceCtx, db: DbSession, planner: PlannerDep
) -> RunDetailRead:
    detail = await runs.decide(
        db, planner, tool_env(db, ctx), run_id, approve=True, is_owner=ctx.is_owner
    )
    return await _detail(db, detail)


@router.post("/runs/{run_id}/reject", response_model=RunDetailRead)
async def reject(
    run_id: uuid.UUID, ctx: WorkspaceCtx, db: DbSession, planner: PlannerDep
) -> RunDetailRead:
    detail = await runs.decide(
        db, planner, tool_env(db, ctx), run_id, approve=False, is_owner=ctx.is_owner
    )
    return await _detail(db, detail)
