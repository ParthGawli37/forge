"""The agent runtime over HTTP: start a planned task at an autonomy level within the
workspace's cap, follow it live, approve or reject what the policy holds for a person, pause,
resume, cancel or retry it, and read the audit trail. Composition of tools, methods and the
background worker happens here (ADR 0018, ADR 0032, ADR 0033)."""

import asyncio
import json
import time
import uuid
from collections.abc import AsyncIterator, Mapping
from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Header, Query, Request, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from forge_app.platform.auth.dependencies import DbSession
from forge_app.platform.db import set_workspace
from forge_app.platform.workspaces import service as workspaces
from forge_app.platform.workspaces.context import WorkspaceContext, WorkspaceCtx
from forge_core.conversation.service import RunStarter
from forge_core.errors import DomainError
from forge_core.runtime import DEFAULT_AUTONOMY, Planner, ToolEnv
from forge_core.runtime import service as runs
from forge_core.runtime.policy import rank
from forge_core.runtime.worker import RunWorker
from testforge.agent import SqlTestforgeWriter, testforge_methods, testforge_tools
from testforge.agent.writer import SERVICE as WRITER
from testforge.assistant import SqlTestforgeReader
from testforge.assistant.reader import SERVICE as READER

type AutonomyLevel = Literal["assist", "supervised", "autonomous"]
router = APIRouter(prefix="/w/{workspace_id}", tags=["runs"])


def build_planner() -> Planner:
    return Planner(testforge_tools(), testforge_methods())


def get_planner(request: Request) -> Planner:
    planner: Planner = request.app.state.planner
    return planner


PlannerDep = Annotated[Planner, Depends(get_planner)]


def build_env(db: AsyncSession, workspace_id: uuid.UUID, user_id: uuid.UUID) -> ToolEnv:
    return ToolEnv(
        workspace_id=workspace_id,
        user_id=user_id,
        services={
            READER: SqlTestforgeReader(db, workspace_id),
            WRITER: SqlTestforgeWriter(db, workspace_id, user_id),
        },
    )


def tool_env(db: AsyncSession, ctx: WorkspaceContext) -> ToolEnv:
    return build_env(db, ctx.workspace_id, ctx.user.id)


async def _scope(db: AsyncSession, workspace_id: uuid.UUID) -> None:
    await set_workspace(db, str(workspace_id))


def build_worker(app_state: Any, planner: Planner) -> RunWorker:
    """The worker reads the session factory from app state on every claim, so tests that
    swap in a transaction-bound factory drive it too."""
    return RunWorker(lambda: app_state.sessionmaker, planner, _scope, build_env)


def get_worker(request: Request) -> RunWorker:
    worker: RunWorker = request.app.state.run_worker
    return worker


WorkerDep = Annotated[RunWorker, Depends(get_worker)]


def run_starter(
    db: AsyncSession, ctx: WorkspaceContext, planner: Planner, worker: RunWorker
) -> RunStarter:
    """Lets the assistant start runs. The run is queued; the reply says where to follow it."""

    async def start(task: str, params: Mapping[str, object]) -> str:
        cap = await workspaces.max_autonomy(db, ctx.workspace_id)
        level = DEFAULT_AUTONOMY if rank(DEFAULT_AUTONOMY) <= rank(cap) else cap
        try:
            await runs.start_run(
                db,
                planner,
                tool_env(db, ctx),
                task=task,
                params=params,
                autonomy=level,
                max_autonomy=cap,
            )
        except DomainError as exc:
            return f"I couldn't plan that: {exc.message}"
        worker.wake()
        return (
            f"I've started it in {level} mode. Follow it on the Runs page: it stops for your "
            "approval before saving anything you have not allowed it to save on its own."
        )

    return start


class TaskRead(BaseModel):
    task: str
    description: str


class RunCreate(BaseModel):
    task: str = Field(min_length=1, max_length=60)
    params: dict[str, Any] = Field(max_length=20)
    # How much FORGE may do without asking; at most the workspace's cap (ADR 0033).
    autonomy: AutonomyLevel = DEFAULT_AUTONOMY


class RunRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    task: str
    title: str
    status: str
    autonomy: str
    error: str | None
    current_activity: str | None
    control: str | None
    created_at: datetime
    updated_at: datetime


class StepRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    ordinal: int
    tool: str
    why: str
    writes: bool
    effect: str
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
    seq: int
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
    body: RunCreate, ctx: WorkspaceCtx, db: DbSession, planner: PlannerDep, worker: WorkerDep
) -> RunDetailRead:
    detail = await runs.start_run(
        db,
        planner,
        tool_env(db, ctx),
        task=body.task,
        params=body.params,
        autonomy=body.autonomy,
        max_autonomy=await workspaces.max_autonomy(db, ctx.workspace_id),
    )
    worker.wake()
    return await _detail(db, detail)


@router.get("/runs/{run_id}", response_model=RunDetailRead)
async def get_run(run_id: uuid.UUID, ctx: WorkspaceCtx, db: DbSession) -> RunDetailRead:
    return await _detail(db, await runs.get_run(db, ctx.workspace_id, run_id))


@router.post("/runs/{run_id}/approve", response_model=RunDetailRead)
async def approve(
    run_id: uuid.UUID, ctx: WorkspaceCtx, db: DbSession, worker: WorkerDep
) -> RunDetailRead:
    detail = await runs.decide(db, tool_env(db, ctx), run_id, approve=True, is_owner=ctx.is_owner)
    worker.wake()
    return await _detail(db, detail)


@router.post("/runs/{run_id}/reject", response_model=RunDetailRead)
async def reject(run_id: uuid.UUID, ctx: WorkspaceCtx, db: DbSession) -> RunDetailRead:
    detail = await runs.decide(db, tool_env(db, ctx), run_id, approve=False, is_owner=ctx.is_owner)
    return await _detail(db, detail)


async def _control(
    run_id: uuid.UUID,
    action: runs.Control,
    ctx: WorkspaceContext,
    db: AsyncSession,
    worker: RunWorker,
) -> RunDetailRead:
    detail = await runs.control_run(db, tool_env(db, ctx), run_id, action, is_owner=ctx.is_owner)
    if detail.run.status == "queued":
        worker.wake()
    return await _detail(db, detail)


@router.post("/runs/{run_id}/pause", response_model=RunDetailRead)
async def pause(
    run_id: uuid.UUID, ctx: WorkspaceCtx, db: DbSession, worker: WorkerDep
) -> RunDetailRead:
    """A queued run pauses now; a running one pauses after its current step."""
    return await _control(run_id, "pause", ctx, db, worker)


@router.post("/runs/{run_id}/resume", response_model=RunDetailRead)
async def resume(
    run_id: uuid.UUID, ctx: WorkspaceCtx, db: DbSession, worker: WorkerDep
) -> RunDetailRead:
    return await _control(run_id, "resume", ctx, db, worker)


@router.post("/runs/{run_id}/cancel", response_model=RunDetailRead)
async def cancel(
    run_id: uuid.UUID, ctx: WorkspaceCtx, db: DbSession, worker: WorkerDep
) -> RunDetailRead:
    """Ends the run; a running one stops after its current step. A pending approval is
    withdrawn."""
    return await _control(run_id, "cancel", ctx, db, worker)


@router.post("/runs/{run_id}/retry", response_model=RunDetailRead)
async def retry(
    run_id: uuid.UUID, ctx: WorkspaceCtx, db: DbSession, worker: WorkerDep
) -> RunDetailRead:
    """Queues a failed run again from the step that failed."""
    return await _control(run_id, "retry", ctx, db, worker)


# Live progress: Server-Sent Events read from the audit log (ADR 0032).
EVENT_POLL_SECONDS = 0.5
EVENT_STREAM_SECONDS = 120  # the browser's EventSource reconnects with Last-Event-ID
LIVE = ("queued", "running")


def _sse(event: str, data: Mapping[str, Any], event_id: int | None = None) -> str:
    head = f"id: {event_id}\n" if event_id is not None else ""
    return f"{head}event: {event}\ndata: {json.dumps(data, default=str)}\n\n"


async def _stream(
    sessions: async_sessionmaker[AsyncSession],
    workspace_id: uuid.UUID,
    run_id: uuid.UUID,
    after: int,
    request: Request,
) -> AsyncIterator[str]:
    deadline = time.monotonic() + EVENT_STREAM_SECONDS
    last_state: tuple[str, str | None] | None = None
    while True:
        async with sessions() as db:
            await set_workspace(db, str(workspace_id))
            detail = await runs.get_run(db, workspace_id, run_id)
            events = [
                AuditRead.model_validate(e).model_dump(mode="json")
                for e in await runs.audit_since(db, workspace_id, run_id, after)
            ]
            run = detail.run
            state = (run.status, run.current_activity)
            snapshot = {
                "status": run.status,
                "current_activity": run.current_activity,
                "steps_done": sum(1 for s in detail.steps if s.status == "succeeded"),
                "steps_total": len(detail.steps),
            }
        for event in events:
            after = int(event["seq"])
            yield _sse("audit", event, after)
        if state != last_state:
            last_state = state
            yield _sse("run", snapshot)
        if state[0] not in LIVE or time.monotonic() > deadline:
            return
        if await request.is_disconnected():
            return
        await asyncio.sleep(EVENT_POLL_SECONDS)


@router.get(
    "/runs/{run_id}/events",
    response_class=StreamingResponse,
    responses={200: {"content": {"text/event-stream": {}}}},
)
async def run_events(
    run_id: uuid.UUID,
    request: Request,
    ctx: WorkspaceCtx,
    db: DbSession,
    after: Annotated[int, Query(ge=0)] = 0,
    last_event_id: Annotated[str | None, Header()] = None,
) -> StreamingResponse:
    """Server-Sent Events for one run: ``audit`` events (newest after ``after`` or the
    ``Last-Event-ID`` header) and a ``run`` event whenever status or activity changes. The
    stream ends when the run stops needing a worker (finished, paused or waiting for approval)
    or after two minutes, and the browser reconnects where it left off."""
    await runs.get_run(db, ctx.workspace_id, run_id)  # 404 before the stream starts
    if last_event_id is not None and last_event_id.isdigit():
        after = max(after, int(last_event_id))
    return StreamingResponse(
        _stream(request.app.state.sessionmaker, ctx.workspace_id, run_id, after, request),
        media_type="text/event-stream",
        headers={"X-Accel-Buffering": "no"},
    )
