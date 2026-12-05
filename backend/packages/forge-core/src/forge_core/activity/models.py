"""Activity tables (prefix ``core_``), workspace-owned and guarded by RLS."""

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from forge_core.conversation.models import HOST_USERS, HOST_WORKSPACES
from forge_core.db import Base

MAX_MINUTES = 24 * 60


class ActivityEvent(Base):
    __tablename__ = "core_activity_events"
    __table_args__ = (
        # Some XP is once per subject (e.g. "case marked ready"): a dedupe key makes a second
        # attempt a no-op instead of double XP.
        UniqueConstraint("workspace_id", "dedupe_key"),
        Index("ix_core_activity_events_user_time", "workspace_id", "user_id", "occurred_at"),
        Index("ix_core_activity_events_scope_time", "workspace_id", "scope_id", "occurred_at"),
        CheckConstraint("xp >= 0", name="xp"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    seq: Mapped[int] = mapped_column(BigInteger, Identity(), unique=True)
    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(HOST_WORKSPACES, ondelete="CASCADE"))
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(HOST_USERS, ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(60))  # e.g. tf.case.created, run.succeeded
    title: Mapped[str] = mapped_column(String(300))  # what a person reads in the timeline
    subject_type: Mapped[str] = mapped_column(String(40))
    subject_id: Mapped[uuid.UUID]
    # Optional grouping a product chooses (TESTFORGE: the project), for filters.
    scope_id: Mapped[uuid.UUID | None]
    xp: Mapped[int] = mapped_column(Integer, default=0)
    dedupe_key: Mapped[str | None] = mapped_column(String(120))
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, server_default="{}")
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class TimeEntry(Base):
    """Time a person logged by hand ("2h exploratory testing on checkout")."""

    __tablename__ = "core_time_entries"
    __table_args__ = (
        CheckConstraint(f"minutes > 0 AND minutes <= {MAX_MINUTES}", name="minutes"),
        Index("ix_core_time_entries_user_day", "workspace_id", "user_id", "day"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(HOST_WORKSPACES, ondelete="CASCADE"))
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(HOST_USERS, ondelete="CASCADE"))
    scope_id: Mapped[uuid.UUID | None]
    day: Mapped[date] = mapped_column(Date)
    minutes: Mapped[int] = mapped_column(Integer)
    category: Mapped[str] = mapped_column(String(40))
    note: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
