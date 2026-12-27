"""FORGE CORE conversation tables (prefix ``core_``), workspace-owned and guarded by RLS.

FORGE CORE needs two things from its host application: a workspace table (``app_workspaces``)
and a user table (``app_users``). They are referenced by name only; no host code is imported.
"""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from forge_core.db import Base

HOST_WORKSPACES = "app_workspaces.id"
HOST_USERS = "app_users.id"


class Conversation(Base):
    __tablename__ = "core_conversations"
    __table_args__ = (
        UniqueConstraint("workspace_id", "id"),
        Index("ix_core_conversations_owner", "workspace_id", "user_id", "updated_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(HOST_WORKSPACES, ondelete="CASCADE"))
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(HOST_USERS, ondelete="CASCADE"))
    title: Mapped[str] = mapped_column(String(200), default="New conversation")
    state: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, server_default="{}")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class Message(Base):
    __tablename__ = "core_messages"
    __table_args__ = (
        ForeignKeyConstraint(
            ["workspace_id", "conversation_id"],
            ["core_conversations.workspace_id", "core_conversations.id"],
            ondelete="CASCADE",
        ),
        CheckConstraint("role IN ('user', 'assistant')", name="role"),
        UniqueConstraint("conversation_id", "seq"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(HOST_WORKSPACES, ondelete="CASCADE"))
    conversation_id: Mapped[uuid.UUID]
    # Order within a conversation. Timestamps tie inside one transaction, so order by seq.
    seq: Mapped[int]
    role: Mapped[str] = mapped_column(String(10))
    content: Mapped[str] = mapped_column(Text)
    intent: Mapped[str | None] = mapped_column(String(60))
    confidence: Mapped[float | None] = mapped_column(Float)
    # The engine's explanation of how it reached the reply (never shown to other users).
    trace: Mapped[list[str]] = mapped_column(JSONB, default=list, server_default="[]")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    @property
    def answered_by(self) -> str | None:
        """The external model that wrote this reply, for conversations from before FORGE
        stopped calling models. New replies are always FORGE's own (None)."""
        for step in self.trace or []:
            if isinstance(step, str) and step.startswith("model answered: "):
                return step.removeprefix("model answered: ")
        return None


class Preference(Base):
    """Facts a user asked FORGE to remember, per workspace (memory, PRD FR-04)."""

    __tablename__ = "core_preferences"
    __table_args__ = (UniqueConstraint("workspace_id", "user_id", "key"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(HOST_WORKSPACES, ondelete="CASCADE"))
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(HOST_USERS, ondelete="CASCADE"))
    key: Mapped[str] = mapped_column(String(60))
    value: Mapped[str] = mapped_column(String(500))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
