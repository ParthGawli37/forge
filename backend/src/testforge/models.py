"""TESTFORGE tables (prefix ``tf_``). Every row belongs to a workspace and is guarded by RLS.

Children reference their parent through a composite foreign key that includes workspace_id,
so the database itself refuses a test case that points at another workspace's project.
"""

import enum
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    DateTime,
    Enum,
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


def _text_enum(cls: type[enum.StrEnum], name: str) -> Enum:
    return Enum(
        cls,
        name=name,
        native_enum=False,
        create_constraint=True,
        length=20,
        values_callable=lambda members: [m.value for m in members],
    )


class Priority(enum.StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class TestCaseStatus(enum.StrEnum):
    DRAFT = "draft"
    READY = "ready"
    DEPRECATED = "deprecated"


class _Timestamps:
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class Project(_Timestamps, Base):
    __tablename__ = "tf_projects"
    __table_args__ = (UniqueConstraint("workspace_id", "id"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("app_workspaces.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default="", server_default="")
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("app_users.id", ondelete="SET NULL")
    )


class Suite(_Timestamps, Base):
    __tablename__ = "tf_suites"
    __table_args__ = (
        UniqueConstraint("workspace_id", "id"),
        ForeignKeyConstraint(
            ["workspace_id", "project_id"],
            ["tf_projects.workspace_id", "tf_projects.id"],
            ondelete="CASCADE",
        ),
        Index("ix_tf_suites_project", "workspace_id", "project_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID]
    project_id: Mapped[uuid.UUID]
    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default="", server_default="")


class TestCase(_Timestamps, Base):
    __tablename__ = "tf_test_cases"
    __test__ = False  # not a pytest test class, despite the name
    __table_args__ = (
        ForeignKeyConstraint(
            ["workspace_id", "project_id"],
            ["tf_projects.workspace_id", "tf_projects.id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["workspace_id", "suite_id"],
            ["tf_suites.workspace_id", "tf_suites.id"],
            # Deleting a suite keeps its cases (they fall back to "no suite").
            ondelete="SET NULL (suite_id)",
        ),
        Index("ix_tf_test_cases_project", "workspace_id", "project_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID]
    project_id: Mapped[uuid.UUID]
    suite_id: Mapped[uuid.UUID | None]
    title: Mapped[str] = mapped_column(String(300))
    preconditions: Mapped[str] = mapped_column(Text, default="", server_default="")
    # [{"id": "<uuid>", "action": "...", "expected": "..."}]; ids let runs record per-step results.
    steps: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list, server_default="[]")
    priority: Mapped[Priority] = mapped_column(
        _text_enum(Priority, "tf_priority"), default=Priority.MEDIUM
    )
    status: Mapped[TestCaseStatus] = mapped_column(
        _text_enum(TestCaseStatus, "tf_test_case_status"), default=TestCaseStatus.DRAFT
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("app_users.id", ondelete="SET NULL")
    )
