"""Runtime tables (prefix ``core_``), workspace-owned and guarded by RLS.

A run has ordered steps; each step records its tool's ``effect`` and the run its ``autonomy``,
and the policy (``policy.py``, ADR 0033) decides which steps wait for an approval request.
Every transition is an audit event. Audit events are append-only by convention (no update or
delete code path).

Runs execute in a background worker (ADR 0032): a ``queued`` run is claimed with a lease, its
steps run one transaction each, and ``control`` asks a running run to pause or cancel between
steps.
"""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Identity,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from forge_core.conversation.models import HOST_USERS, HOST_WORKSPACES
from forge_core.db import Base
from forge_core.runtime.policy import AUTONOMY_LEVELS
from forge_core.runtime.tools import EFFECTS

# The host's table of AI actors and agents (ADR 0040); FORGE CORE names it, never imports it.
HOST_ACTORS = "app_actors.id"

RUN_STATUSES = (
    "queued",
    "running",
    "paused",
    "awaiting_approval",
    "succeeded",
    "failed",
    "rejected",
    "cancelled",
)
STEP_STATUSES = ("pending", "awaiting_approval", "succeeded", "failed", "skipped")
APPROVAL_STATUSES = ("pending", "approved", "rejected", "withdrawn")
CONTROLS = ("pause", "cancel")
# Runs a worker may hold; a lease that runs out means the worker died and the run is reclaimed.
ACTIVE_STATUSES = ("queued", "running")


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


class AgentRun(Base):
    __tablename__ = "core_agent_runs"
    __table_args__ = (
        UniqueConstraint("workspace_id", "id"),
        CheckConstraint(_in("status", RUN_STATUSES), name="status"),
        CheckConstraint(_in("control", CONTROLS), name="control"),
        CheckConstraint(_in("autonomy", AUTONOMY_LEVELS), name="autonomy"),
        Index("ix_core_agent_runs_recent", "workspace_id", "created_at"),
        Index(
            "ix_core_agent_runs_active",
            "updated_at",
            postgresql_where=text(_in("status", ACTIVE_STATUSES)),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(HOST_WORKSPACES, ondelete="CASCADE"))
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey(HOST_USERS, ondelete="CASCADE"))
    task: Mapped[str] = mapped_column(String(60))
    title: Mapped[str] = mapped_column(String(200))
    params: Mapped[dict[str, Any]] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(String(20))
    # How much FORGE may do without asking (ADR 0033), fixed when the run starts.
    autonomy: Mapped[str] = mapped_column(
        String(12), default="supervised", server_default="supervised"
    )
    error: Mapped[str | None] = mapped_column(Text)
    # What the worker is doing now, in words a person reads ("Designing boundary cases").
    current_activity: Mapped[str | None] = mapped_column(String(300))
    # A request from a person to a running run, honoured between steps.
    control: Mapped[str | None] = mapped_column(String(10))
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    attempts: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class AgentStep(Base):
    __tablename__ = "core_agent_steps"
    __table_args__ = (
        ForeignKeyConstraint(
            ["workspace_id", "run_id"],
            ["core_agent_runs.workspace_id", "core_agent_runs.id"],
            ondelete="CASCADE",
        ),
        UniqueConstraint("run_id", "ordinal"),
        CheckConstraint(_in("status", STEP_STATUSES), name="status"),
        CheckConstraint(_in("effect", EFFECTS), name="effect"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(HOST_WORKSPACES, ondelete="CASCADE"))
    run_id: Mapped[uuid.UUID]
    ordinal: Mapped[int]
    tool: Mapped[str] = mapped_column(String(60))
    why: Mapped[str] = mapped_column(String(300), default="")
    writes: Mapped[bool]  # kept for readers of older rows: effect != "read"
    effect: Mapped[str] = mapped_column(String(20))
    args: Mapped[dict[str, Any]] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(String(20), default="pending")
    summary: Mapped[str | None] = mapped_column(Text)
    output: Mapped[dict[str, Any] | None] = mapped_column(JSONB)


class ApprovalRequest(Base):
    """A person must approve before something privileged happens. Generic: the subject may be
    an agent run step today, and later another kind of operation (e.g. a device agent's tool
    install), identified by ``subject_type`` and ``subject_id``."""

    __tablename__ = "core_approval_requests"
    __table_args__ = (
        CheckConstraint(_in("status", APPROVAL_STATUSES), name="status"),
        Index("ix_core_approval_requests_subject", "workspace_id", "subject_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(HOST_WORKSPACES, ondelete="CASCADE"))
    subject_type: Mapped[str] = mapped_column(String(40))
    subject_id: Mapped[uuid.UUID]
    requested_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey(HOST_USERS, ondelete="SET NULL")
    )
    # What will happen, written for the approver, with resolved arguments.
    preview: Mapped[str] = mapped_column(Text)
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, server_default="{}")
    status: Mapped[str] = mapped_column(String(20), default="pending")
    decided_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey(HOST_USERS, ondelete="SET NULL")
    )
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class AuditEvent(Base):
    __tablename__ = "core_audit_events"
    __table_args__ = (Index("ix_core_audit_events_subject", "workspace_id", "subject_id"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    # Insertion order: timestamps tie inside one transaction.
    seq: Mapped[int] = mapped_column(BigInteger, Identity(), unique=True)
    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(HOST_WORKSPACES, ondelete="CASCADE"))
    actor_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey(HOST_USERS, ondelete="SET NULL"))
    # When an AI actor or agent did it (ADR 0040), its id; actor_id is then the person it
    # acted for. NULL for people working in the UI.
    agent_actor_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey(HOST_ACTORS, ondelete="SET NULL")
    )
    # "api" when an actor token made the request, "mcp" for the MCP gateway; NULL otherwise.
    via: Mapped[str | None] = mapped_column(String(10))
    action: Mapped[str] = mapped_column(String(60))
    subject_type: Mapped[str] = mapped_column(String(40))
    subject_id: Mapped[uuid.UUID]
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, server_default="{}")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
