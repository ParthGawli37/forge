"""Run use cases: start, execute (in the worker), approve, reject, pause, resume, cancel,
retry, read. This service commits.

Starting a run only plans it and stores it as ``queued`` (ADR 0032). A background worker
claims it (``worker.py``) and calls ``execute_run``, which runs one step per transaction, so a
crash loses at most the step in flight and its writes roll back with it.

Whether a step waits for a person is decided here, in code, by the autonomy policy
(``policy.py``, ADR 0033) from the step's ``effect`` and the run's ``autonomy``, never by a
prompt. A step that needs approval stops the run at ``awaiting_approval`` with a pending
approval request showing exactly what will happen (arguments resolved). Under ``supervised``,
one request covers every remaining reversible write whose arguments are already known.
Approving queues the run again and the worker runs those steps; rejecting ends the run and
skips the rest. A non-read step that runs without a request is audited as
``step.auto_approved``. A failing
step fails the run with a plain message; ``retry`` queues it again from that step.

A person can pause or cancel a queued or running run. A running run honours the request
between steps (``control``), never in the middle of one.

Who may decide or control: the person who started the run, or a workspace owner
(``is_owner``, from the host). Every transition is written to the audit log in the same
transaction.
"""

import logging
import uuid
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from forge_core import activity
from forge_core.errors import (
    ConflictError,
    DomainError,
    ForbiddenError,
    InvalidError,
    NotFoundError,
)
from forge_core.runtime import policy
from forge_core.runtime.models import AgentRun, AgentStep, ApprovalRequest, AuditEvent
from forge_core.runtime.planner import Planner, resolve
from forge_core.runtime.policy import AUTONOMY_LEVELS, DEFAULT_AUTONOMY, Autonomy
from forge_core.runtime.tools import EFFECTS, Effect, Tool, ToolEnv

logger = logging.getLogger(__name__)
SUBJECT_RUN = "agent_run"
MAX_PREVIEW = 4000
MAX_ATTEMPTS = 3  # claims of one run before it is failed: a step that kills the worker
LEASE_SECONDS = 60
SETTLED = ("succeeded", "failed", "rejected", "cancelled")

type EnvFactory = Callable[[], ToolEnv]
type Control = Literal["pause", "resume", "cancel", "retry"]


@dataclass(frozen=True)
class RunDetail:
    run: AgentRun
    steps: list[AgentStep]
    approvals: list[ApprovalRequest]


def audit(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    actor_id: uuid.UUID | None,
    action: str,
    subject_type: str,
    subject_id: uuid.UUID,
    details: Mapping[str, Any] | None = None,
    *,
    agent_actor_id: uuid.UUID | None = None,
    via: str | None = None,
) -> None:
    """Append an audit event (no commit: it shares the caller's transaction). ``actor_id`` is
    the person; ``agent_actor_id`` the AI actor or agent that acted for them, if any."""
    db.add(
        AuditEvent(
            workspace_id=workspace_id,
            actor_id=actor_id,
            agent_actor_id=agent_actor_id,
            via=via,
            action=action,
            subject_type=subject_type,
            subject_id=subject_id,
            details=dict(details or {}),
        )
    )


async def start_run(
    db: AsyncSession,
    planner: Planner,
    env: ToolEnv,
    *,
    task: str,
    params: Mapping[str, Any],
    autonomy: str = DEFAULT_AUTONOMY,
    max_autonomy: Autonomy = DEFAULT_AUTONOMY,
) -> RunDetail:
    """Plan and queue. Nothing runs here; the worker picks the run up. ``max_autonomy`` is the
    host's cap for this workspace (an Owner sets it); asking for more is refused."""
    level = check_autonomy(autonomy, max_autonomy)
    steps = planner.plan(task, params)  # InvalidError on bad parameters: nothing is stored
    method = planner.methods[task]
    run = AgentRun(
        workspace_id=env.workspace_id,
        created_by=env.user_id,
        task=task,
        title=method.description[:200],
        params=dict(params),
        status="queued",
        autonomy=level,
        current_activity="Waiting to start",
    )
    db.add(run)
    await db.flush()
    for i, step in enumerate(steps):
        db.add(
            AgentStep(
                workspace_id=env.workspace_id,
                run_id=run.id,
                ordinal=i,
                tool=step.tool,
                why=step.why[:300],
                effect=planner.tool(step.tool).effect,
                writes=planner.tool(step.tool).effect != "read",
                args=dict(step.args),
                status="pending",
            )
        )
    audit(
        db,
        env.workspace_id,
        env.user_id,
        "run.started",
        SUBJECT_RUN,
        run.id,
        {"task": task, "autonomy": level},
    )
    await db.commit()
    return await get_run(db, env.workspace_id, run.id)


def check_autonomy(autonomy: str, max_autonomy: Autonomy) -> Autonomy:
    """The requested level, if it is a level and within the workspace's cap."""
    for level in AUTONOMY_LEVELS:
        if level == autonomy:
            if policy.rank(level) > policy.rank(max_autonomy):
                raise ForbiddenError(
                    f"This workspace allows runs up to {max_autonomy}. "
                    "A workspace owner can change that in the workspace settings."
                )
            return level
    raise InvalidError(f"Autonomy must be one of: {', '.join(AUTONOMY_LEVELS)}.")


async def _steps(db: AsyncSession, run: AgentRun) -> list[AgentStep]:
    rows = await db.scalars(
        select(AgentStep)
        .where(AgentStep.workspace_id == run.workspace_id, AgentStep.run_id == run.id)
        .order_by(AgentStep.ordinal)
    )
    return list(rows)


async def _approved_steps(db: AsyncSession, run: AgentRun) -> set[int]:
    rows = await db.scalars(
        select(ApprovalRequest).where(
            ApprovalRequest.workspace_id == run.workspace_id,
            ApprovalRequest.subject_type == SUBJECT_RUN,
            ApprovalRequest.subject_id == run.id,
            ApprovalRequest.status == "approved",
        )
    )
    approved: set[int] = set()
    for a in rows:
        approved.add(int(a.details["step"]))
        approved.update(int(n) for n in a.details.get("steps", []))
    return approved


async def execute_run(
    db: AsyncSession,
    planner: Planner,
    env: ToolEnv,
    run_id: uuid.UUID,
    *,
    lease_seconds: int = LEASE_SECONDS,
) -> None:
    """Worker entry: run steps of a claimed run until it settles, needs approval or is
    paused. One transaction per step; the run row is locked at each step boundary so a pause
    or cancel request and the next step never interleave."""
    while await _execute_next(db, planner, env, run_id, lease_seconds):
        pass


async def _execute_next(
    db: AsyncSession, planner: Planner, env: ToolEnv, run_id: uuid.UUID, lease_seconds: int
) -> bool:
    """Do one thing and commit. True when there is more to do."""
    run = await _locked_run(db, env.workspace_id, run_id)
    if run.status != "running":
        await db.commit()
        return False
    actor = run.created_by
    if run.control is not None:
        action = run.control
        run.control = None
        _release(run)
        if action == "cancel":
            await _cancel(db, run, actor)
        else:
            run.status, run.current_activity = "paused", "Paused"
            audit(db, run.workspace_id, actor, "run.paused", SUBJECT_RUN, run.id)
        await db.commit()
        return False
    if run.attempts > MAX_ATTEMPTS:
        _release(run)
        run.status, run.current_activity = "failed", None
        run.error = "The run stopped the worker several times and was given up."
        audit(db, run.workspace_id, actor, "run.failed", SUBJECT_RUN, run.id, {"error": run.error})
        await db.commit()
        return False
    steps = await _steps(db, run)
    step = next((s for s in steps if s.status in ("pending", "awaiting_approval")), None)
    if step is None:
        await _succeed(db, run)
        await db.commit()
        return False
    outputs: list[Mapping[str, Any]] = [s.output or {} for s in steps]
    try:
        args = resolve(step.args, outputs)
    except DomainError as exc:
        _fail(db, run, step, exc.message)
        await db.commit()
        return False
    tool = planner.tool(step.tool)
    autonomy = _autonomy(run)
    if policy.needs_approval(_effect(step), autonomy):
        if step.ordinal not in await _approved_steps(db, run):
            group: list[tuple[AgentStep, Tool, Mapping[str, Any]]] = [(step, tool, args)]
            if policy.approves_together(_effect(step), autonomy):
                group += _later_like(planner, steps, step, outputs)
            await _request_approval(db, run, group)
            await db.commit()
            return False
    elif _effect(step) != "read":
        audit(
            db,
            run.workspace_id,
            actor,
            "step.auto_approved",
            SUBJECT_RUN,
            run.id,
            {"step": step.ordinal, "effect": step.effect, "autonomy": autonomy},
        )
    run.current_activity = f"{tool.description} (step {step.ordinal + 1} of {len(steps)})"[:300]
    run.lease_until = datetime.now(UTC) + timedelta(seconds=lease_seconds)
    try:
        async with db.begin_nested():  # the tool's writes roll back if it fails
            result = await tool.run(env, args)
    except DomainError as exc:
        _fail(db, run, step, exc.message)
        await db.commit()
        return False
    except Exception:
        logger.exception("tool failed", extra={"tool": step.tool, "run_id": str(run.id)})
        _fail(db, run, step, "The step failed unexpectedly. The error was logged.")
        await db.commit()
        return False
    step.status, step.summary, step.output = "succeeded", result.summary, dict(result.data)
    run.attempts = 0  # progress: only claims that end in a crash count towards giving up
    audit(
        db,
        run.workspace_id,
        actor,
        "step.succeeded",
        SUBJECT_RUN,
        run.id,
        {"step": step.ordinal, "tool": step.tool, "summary": result.summary},
    )
    await db.commit()
    return True


def _effect(step: AgentStep) -> Effect:
    for effect in EFFECTS:
        if effect == step.effect:
            return effect
    return "write_final"  # an unknown effect is treated as the most careful one


def _autonomy(run: AgentRun) -> Autonomy:
    for level in AUTONOMY_LEVELS:
        if level == run.autonomy:
            return level
    return "assist"


def _later_like(
    planner: Planner,
    steps: Sequence[AgentStep],
    first: AgentStep,
    outputs: Sequence[Mapping[str, Any]],
) -> list[tuple[AgentStep, Tool, Mapping[str, Any]]]:
    """Later pending steps with the same effect whose arguments are already known, so one
    approval can show exactly what each will do. A step whose arguments depend on a step not
    yet run asks on its own later."""
    group: list[tuple[AgentStep, Tool, Mapping[str, Any]]] = []
    for later in steps[first.ordinal + 1 :]:
        if later.status != "pending" or later.effect != first.effect:
            continue
        try:
            args = resolve(later.args, outputs)
        except DomainError:
            continue
        group.append((later, planner.tool(later.tool), args))
    return group


def _release(run: AgentRun) -> None:
    """The worker let go of the run normally: claims so far were not crashes."""
    run.lease_until = None
    run.attempts = 0


async def _succeed(db: AsyncSession, run: AgentRun) -> None:
    _release(run)
    run.status, run.current_activity = "succeeded", None
    audit(db, run.workspace_id, run.created_by, "run.succeeded", SUBJECT_RUN, run.id)
    await activity.record(
        db,
        workspace_id=run.workspace_id,
        user_id=run.created_by,
        kind="run.succeeded",
        title=f"Agent run finished: {run.title}",
        subject_type=SUBJECT_RUN,
        subject_id=run.id,
        xp=activity.XP_RUN_SUCCEEDED,
        dedupe_key=f"run:{run.id}",
    )


def _fail(db: AsyncSession, run: AgentRun, step: AgentStep, message: str) -> None:
    _release(run)
    step.status, step.summary = "failed", message
    run.status, run.error, run.current_activity = "failed", message, None
    audit(
        db,
        run.workspace_id,
        run.created_by,
        "run.failed",
        SUBJECT_RUN,
        run.id,
        {"step": step.ordinal, "error": message},
    )


async def _request_approval(
    db: AsyncSession, run: AgentRun, group: Sequence[tuple[AgentStep, Tool, Mapping[str, Any]]]
) -> None:
    step = group[0][0]
    previews = [describe(tool.description, s.why, args) for s, tool, args in group]
    if len(group) > 1:
        previews = [f"{i}. {p}" for i, p in enumerate(previews, start=1)]
        previews.insert(0, f"One approval covers these {len(group)} steps:")
    preview = "\n\n".join(previews)[:MAX_PREVIEW]
    _release(run)
    for s, _tool, _args in group:
        s.status = "awaiting_approval"
    run.status = "awaiting_approval"
    run.current_activity = "Waiting for your approval"
    approval = ApprovalRequest(
        workspace_id=run.workspace_id,
        subject_type=SUBJECT_RUN,
        subject_id=run.id,
        requested_by=run.created_by,
        preview=preview,
        details={
            "step": step.ordinal,
            "tool": step.tool,
            "steps": [s.ordinal for s, _tool, _args in group],
        },
        status="pending",
    )
    db.add(approval)
    await db.flush()
    audit(
        db,
        run.workspace_id,
        run.created_by,
        "approval.requested",
        SUBJECT_RUN,
        run.id,
        {"step": step.ordinal, "approval_id": str(approval.id)},
    )


async def _cancel(db: AsyncSession, run: AgentRun, actor: uuid.UUID) -> None:
    run.status, run.current_activity, run.control = "cancelled", None, None
    _release(run)
    for step in await _steps(db, run):
        if step.status in ("pending", "awaiting_approval"):
            step.status = "skipped"
    for approval in await _approvals(db, run, status="pending"):
        approval.status = "withdrawn"
        approval.decided_by, approval.decided_at = actor, datetime.now(UTC)
    audit(db, run.workspace_id, actor, "run.cancelled", SUBJECT_RUN, run.id)


async def _approvals(
    db: AsyncSession, run: AgentRun, *, status: str | None = None
) -> list[ApprovalRequest]:
    query = select(ApprovalRequest).where(
        ApprovalRequest.workspace_id == run.workspace_id,
        ApprovalRequest.subject_type == SUBJECT_RUN,
        ApprovalRequest.subject_id == run.id,
    )
    if status is not None:
        query = query.where(ApprovalRequest.status == status)
    rows = await db.scalars(query.order_by(ApprovalRequest.created_at, ApprovalRequest.id))
    return list(rows)


def describe(description: str, why: str, args: Mapping[str, Any]) -> str:
    lines = [description + (f" ({why})" if why else "")]
    for key, value in args.items():
        if isinstance(value, list):
            lines.append(f"{key}: {len(value)} item(s)")
            lines += [f"  - {_short(v)}" for v in value[:50]]
            if len(value) > 50:
                lines.append(f"  ...and {len(value) - 50} more")
        else:
            lines.append(f"{key}: {_short(value)}")
    return "\n".join(lines)[:MAX_PREVIEW]


def _short(value: Any) -> str:
    if isinstance(value, Mapping):
        return str(value.get("title") or value.get("name") or value)[:200]
    return str(value)[:200]


async def _pending_approval(db: AsyncSession, run: AgentRun) -> ApprovalRequest:
    approval = await db.scalar(
        select(ApprovalRequest)
        .where(
            ApprovalRequest.workspace_id == run.workspace_id,
            ApprovalRequest.subject_type == SUBJECT_RUN,
            ApprovalRequest.subject_id == run.id,
            ApprovalRequest.status == "pending",
        )
        .with_for_update()
    )
    if approval is None or run.status != "awaiting_approval":
        raise ConflictError("This run is not waiting for approval.")
    return approval


async def _locked_run(db: AsyncSession, workspace_id: uuid.UUID, run_id: uuid.UUID) -> AgentRun:
    run = await db.scalar(
        select(AgentRun)
        .where(AgentRun.workspace_id == workspace_id, AgentRun.id == run_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if run is None:
        raise NotFoundError("Run not found.")
    return run


def _check_may_decide(run: AgentRun, user_id: uuid.UUID, is_owner: bool) -> None:
    if not (is_owner or run.created_by == user_id):
        raise ForbiddenError(
            "Only the person who started this run or a workspace owner can decide."
        )


async def decide(
    db: AsyncSession,
    env: ToolEnv,
    run_id: uuid.UUID,
    *,
    approve: bool,
    is_owner: bool,
) -> RunDetail:
    """Approve (queue the run so the worker runs the step) or reject (end the run). Row locks
    make a double click or two approvers at once safe: the second sees no pending request."""
    run = await _locked_run(db, env.workspace_id, run_id)
    _check_may_decide(run, env.user_id, is_owner)
    approval = await _pending_approval(db, run)
    approval.status = "approved" if approve else "rejected"
    approval.decided_by, approval.decided_at = env.user_id, datetime.now(UTC)
    step_no = int(approval.details["step"])
    audit(
        db,
        env.workspace_id,
        env.user_id,
        "approval.approved" if approve else "approval.rejected",
        SUBJECT_RUN,
        run.id,
        {"step": step_no, "approval_id": str(approval.id)},
    )
    if approve:
        await activity.record(
            db,
            workspace_id=env.workspace_id,
            user_id=env.user_id,
            kind="approval.approved",
            title=f"Approved a step of: {run.title}",
            subject_type=SUBJECT_RUN,
            subject_id=run.id,
            xp=activity.XP_APPROVAL_APPROVED,
            dedupe_key=f"approval:{approval.id}",
        )
        run.status, run.current_activity = "queued", "Approved, waiting to continue"
    else:
        run.status, run.current_activity = "rejected", None
        for step in await _steps(db, run):
            if step.status in ("pending", "awaiting_approval"):
                step.status = "skipped"
        audit(db, env.workspace_id, env.user_id, "run.rejected", SUBJECT_RUN, run.id)
    await db.commit()
    return await get_run(db, env.workspace_id, run.id)


async def control_run(
    db: AsyncSession,
    env: ToolEnv,
    run_id: uuid.UUID,
    action: Control,
    *,
    is_owner: bool,
) -> RunDetail:
    """Pause, resume, cancel or retry. A running run is asked to pause or cancel and does so
    between steps; everything else changes at once."""
    run = await _locked_run(db, env.workspace_id, run_id)
    _check_may_decide(run, env.user_id, is_owner)
    actor = env.user_id
    if action == "pause":
        if run.status == "queued":
            run.status, run.current_activity = "paused", "Paused"
            audit(db, run.workspace_id, actor, "run.paused", SUBJECT_RUN, run.id)
        elif run.status == "running":
            run.control = "pause"
            audit(db, run.workspace_id, actor, "run.pause_requested", SUBJECT_RUN, run.id)
        else:
            raise ConflictError("Only a queued or running run can be paused.")
    elif action == "resume":
        if run.status != "paused":
            raise ConflictError("Only a paused run can be resumed.")
        run.status, run.current_activity = "queued", "Waiting to continue"
        audit(db, run.workspace_id, actor, "run.resumed", SUBJECT_RUN, run.id)
    elif action == "cancel":
        if run.status in SETTLED:
            raise ConflictError("This run has already finished.")
        if run.status == "running":
            run.control = "cancel"
            audit(db, run.workspace_id, actor, "run.cancel_requested", SUBJECT_RUN, run.id)
        else:
            await _cancel(db, run, actor)
    else:  # retry
        if run.status != "failed":
            raise ConflictError("Only a failed run can be retried.")
        for step in await _steps(db, run):
            if step.status == "failed":
                step.status, step.summary = "pending", None
        run.status, run.error, run.attempts = "queued", None, 0
        run.current_activity = "Waiting to retry"
        audit(db, run.workspace_id, actor, "run.retried", SUBJECT_RUN, run.id)
    await db.commit()
    return await get_run(db, env.workspace_id, run.id)


async def list_runs(
    db: AsyncSession, workspace_id: uuid.UUID, limit: int = 50
) -> Sequence[AgentRun]:
    rows = await db.scalars(
        select(AgentRun)
        .where(AgentRun.workspace_id == workspace_id)
        .order_by(AgentRun.created_at.desc(), AgentRun.id)
        .limit(limit)
    )
    return list(rows)


async def get_run(db: AsyncSession, workspace_id: uuid.UUID, run_id: uuid.UUID) -> RunDetail:
    run = await db.scalar(
        select(AgentRun).where(AgentRun.workspace_id == workspace_id, AgentRun.id == run_id)
    )
    if run is None:
        raise NotFoundError("Run not found.")
    return RunDetail(run, await _steps(db, run), await _approvals(db, run))


async def audit_log(
    db: AsyncSession, workspace_id: uuid.UUID, subject_id: uuid.UUID
) -> Sequence[AuditEvent]:
    rows = await db.scalars(
        select(AuditEvent)
        .where(AuditEvent.workspace_id == workspace_id, AuditEvent.subject_id == subject_id)
        .order_by(AuditEvent.seq)
    )
    return list(rows)


async def audit_since(
    db: AsyncSession, workspace_id: uuid.UUID, subject_id: uuid.UUID, after_seq: int
) -> Sequence[AuditEvent]:
    """Audit events after a sequence number, oldest first: the live progress feed."""
    rows = await db.scalars(
        select(AuditEvent)
        .where(
            AuditEvent.workspace_id == workspace_id,
            AuditEvent.subject_id == subject_id,
            AuditEvent.seq > after_seq,
        )
        .order_by(AuditEvent.seq)
        .limit(200)
    )
    return list(rows)
