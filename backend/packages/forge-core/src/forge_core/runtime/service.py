"""Run use cases: start, approve, reject, cancel, read. This service commits.

Execution: steps run in order. A read-only step runs immediately. Before a step that writes,
the run stops at ``awaiting_approval`` with a pending approval request showing exactly what
will happen (arguments resolved). Approving runs that step and continues; rejecting ends the
run and skips the rest. A failing step fails the run with a plain message.

Who may decide: the person who started the run, or a workspace owner (``can_decide``, from
the host). Every transition is written to the audit log in the same transaction.
"""

import logging
import uuid
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from forge_core import activity
from forge_core.errors import ConflictError, DomainError, ForbiddenError, NotFoundError
from forge_core.runtime.models import AgentRun, AgentStep, ApprovalRequest, AuditEvent
from forge_core.runtime.planner import Planner, resolve
from forge_core.runtime.tools import ToolEnv

logger = logging.getLogger(__name__)
SUBJECT_RUN = "agent_run"
MAX_PREVIEW = 4000

type EnvFactory = Callable[[], ToolEnv]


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
) -> None:
    """Append an audit event (no commit: it shares the caller's transaction)."""
    db.add(
        AuditEvent(
            workspace_id=workspace_id,
            actor_id=actor_id,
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
) -> RunDetail:
    steps = planner.plan(task, params)  # InvalidError on bad parameters: nothing is stored
    method = planner.methods[task]
    run = AgentRun(
        workspace_id=env.workspace_id,
        created_by=env.user_id,
        task=task,
        title=method.description[:200],
        params=dict(params),
        status="running",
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
                writes=planner.tool(step.tool).writes,
                args=dict(step.args),
                status="pending",
            )
        )
    audit(db, env.workspace_id, env.user_id, "run.started", SUBJECT_RUN, run.id, {"task": task})
    await db.flush()
    await _advance(db, planner, env, run)
    await db.commit()
    return await get_run(db, env.workspace_id, run.id)


async def _steps(db: AsyncSession, run: AgentRun) -> list[AgentStep]:
    rows = await db.scalars(
        select(AgentStep)
        .where(AgentStep.workspace_id == run.workspace_id, AgentStep.run_id == run.id)
        .order_by(AgentStep.ordinal)
    )
    return list(rows)


async def _advance(
    db: AsyncSession, planner: Planner, env: ToolEnv, run: AgentRun, approved: int | None = None
) -> None:
    """Run pending steps until the run finishes or needs approval."""
    steps = await _steps(db, run)
    outputs: list[Mapping[str, Any]] = [s.output or {} for s in steps]
    for step in steps:
        if step.status == "succeeded":
            continue
        if step.status not in ("pending", "awaiting_approval"):
            break
        try:
            args = resolve(step.args, outputs)
        except DomainError as exc:
            _fail(db, env, run, step, exc.message)
            return
        if step.writes and step.ordinal != approved:
            await _request_approval(db, planner, env, run, step, args)
            return
        try:
            result = await planner.tool(step.tool).run(env, args)
        except DomainError as exc:
            _fail(db, env, run, step, exc.message)
            return
        except Exception:
            logger.exception("tool failed", extra={"tool": step.tool, "run_id": str(run.id)})
            _fail(db, env, run, step, "The step failed unexpectedly. The error was logged.")
            return
        step.status, step.summary, step.output = "succeeded", result.summary, dict(result.data)
        outputs[step.ordinal] = step.output
        audit(
            db,
            env.workspace_id,
            env.user_id,
            "step.succeeded",
            SUBJECT_RUN,
            run.id,
            {"step": step.ordinal, "tool": step.tool, "summary": result.summary},
        )
    run.status = "succeeded"
    audit(db, env.workspace_id, env.user_id, "run.succeeded", SUBJECT_RUN, run.id)
    await activity.record(
        db,
        workspace_id=env.workspace_id,
        user_id=run.created_by,
        kind="run.succeeded",
        title=f"Agent run finished: {run.title}",
        subject_type=SUBJECT_RUN,
        subject_id=run.id,
        xp=activity.XP_RUN_SUCCEEDED,
        dedupe_key=f"run:{run.id}",
    )


def _fail(db: AsyncSession, env: ToolEnv, run: AgentRun, step: AgentStep, message: str) -> None:
    step.status, step.summary = "failed", message
    run.status, run.error = "failed", message
    audit(
        db,
        env.workspace_id,
        env.user_id,
        "run.failed",
        SUBJECT_RUN,
        run.id,
        {"step": step.ordinal, "error": message},
    )


async def _request_approval(
    db: AsyncSession,
    planner: Planner,
    env: ToolEnv,
    run: AgentRun,
    step: AgentStep,
    args: Mapping[str, Any],
) -> None:
    tool = planner.tool(step.tool)
    preview = describe(tool.description, step.why, args)
    step.status = "awaiting_approval"
    run.status = "awaiting_approval"
    approval = ApprovalRequest(
        workspace_id=env.workspace_id,
        subject_type=SUBJECT_RUN,
        subject_id=run.id,
        requested_by=run.created_by,
        preview=preview,
        details={"step": step.ordinal, "tool": step.tool},
        status="pending",
    )
    db.add(approval)
    await db.flush()
    audit(
        db,
        env.workspace_id,
        env.user_id,
        "approval.requested",
        SUBJECT_RUN,
        run.id,
        {"step": step.ordinal, "approval_id": str(approval.id)},
    )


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
    )
    if run is None:
        raise NotFoundError("Run not found.")
    return run


async def decide(
    db: AsyncSession,
    planner: Planner,
    env: ToolEnv,
    run_id: uuid.UUID,
    *,
    approve: bool,
    is_owner: bool,
) -> RunDetail:
    """Approve (run the step and continue) or reject (end the run). Row locks make a double
    click or two approvers at once safe: the second sees no pending request."""
    run = await _locked_run(db, env.workspace_id, run_id)
    if not (is_owner or run.created_by == env.user_id):
        raise ForbiddenError(
            "Only the person who started this run or a workspace owner can decide."
        )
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
        run.status = "running"
        await _advance(db, planner, env, run, approved=step_no)
    else:
        run.status = "rejected"
        for step in await _steps(db, run):
            if step.status in ("pending", "awaiting_approval"):
                step.status = "skipped"
        audit(db, env.workspace_id, env.user_id, "run.rejected", SUBJECT_RUN, run.id)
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
    approvals = await db.scalars(
        select(ApprovalRequest)
        .where(
            ApprovalRequest.workspace_id == workspace_id,
            ApprovalRequest.subject_type == SUBJECT_RUN,
            ApprovalRequest.subject_id == run.id,
        )
        .order_by(ApprovalRequest.created_at, ApprovalRequest.id)
    )
    return RunDetail(run, await _steps(db, run), list(approvals))


async def audit_log(
    db: AsyncSession, workspace_id: uuid.UUID, subject_id: uuid.UUID
) -> Sequence[AuditEvent]:
    rows = await db.scalars(
        select(AuditEvent)
        .where(AuditEvent.workspace_id == workspace_id, AuditEvent.subject_id == subject_id)
        .order_by(AuditEvent.seq)
    )
    return list(rows)
