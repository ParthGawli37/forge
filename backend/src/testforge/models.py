"""TESTFORGE tables (prefix ``tf_``). Every row belongs to a workspace and is guarded by RLS.

Children reference their parent through a composite foreign key that includes workspace_id,
so the database itself refuses a test case that points at another workspace's project.
"""

import enum
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    Computed,
    DateTime,
    Enum,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, TSVECTOR
from sqlalchemy.orm import Mapped, deferred, mapped_column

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
        # Lets run results reference a case together with its workspace (composite FK).
        UniqueConstraint("workspace_id", "id"),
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


class TestRunStatus(enum.StrEnum):
    OPEN = "open"
    COMPLETED = "completed"


class ResultStatus(enum.StrEnum):
    UNTESTED = "untested"
    PASSED = "passed"
    FAILED = "failed"
    BLOCKED = "blocked"
    SKIPPED = "skipped"


class TestRun(_Timestamps, Base):
    """One execution of a set of test cases in a project (a cycle, a build, a regression pass)."""

    __tablename__ = "tf_test_runs"
    __test__ = False
    __table_args__ = (
        UniqueConstraint("workspace_id", "id"),
        ForeignKeyConstraint(
            ["workspace_id", "project_id"],
            ["tf_projects.workspace_id", "tf_projects.id"],
            ondelete="CASCADE",
        ),
        Index("ix_tf_test_runs_project", "workspace_id", "project_id", "created_at"),
        UniqueConstraint("project_id", "file_sha256"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID]
    project_id: Mapped[uuid.UUID]
    name: Mapped[str] = mapped_column(String(200))
    environment: Mapped[str] = mapped_column(String(200), default="", server_default="")
    status: Mapped[TestRunStatus] = mapped_column(
        _text_enum(TestRunStatus, "tf_test_run_status"), default=TestRunStatus.OPEN
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("app_users.id", ondelete="SET NULL")
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Imported runs (M17): where they came from. Manual runs keep the defaults.
    source: Mapped[str] = mapped_column(String(20), default="manual", server_default="manual")
    tool_version: Mapped[str] = mapped_column(String(40), default="", server_default="")
    build_label: Mapped[str] = mapped_column(String(100), default="", server_default="")
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    flaky: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    # SHA-256 of an uploaded report: the same file imported twice returns the first run.
    file_sha256: Mapped[str | None] = mapped_column(String(64))


class TestResult(_Timestamps, Base):
    """A case inside a run. The case is copied (title, steps, priority) when the run starts, so
    later edits or deletion of the case never rewrite what was actually executed."""

    __tablename__ = "tf_test_results"
    __test__ = False
    __table_args__ = (
        UniqueConstraint("workspace_id", "id"),
        UniqueConstraint("run_id", "position"),
        ForeignKeyConstraint(
            ["workspace_id", "run_id"],
            ["tf_test_runs.workspace_id", "tf_test_runs.id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["workspace_id", "test_case_id"],
            ["tf_test_cases.workspace_id", "tf_test_cases.id"],
            ondelete="SET NULL (test_case_id)",
        ),
        Index("ix_tf_test_results_run", "workspace_id", "run_id", "position"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID]
    run_id: Mapped[uuid.UUID]
    test_case_id: Mapped[uuid.UUID | None]
    position: Mapped[int]
    title: Mapped[str] = mapped_column(String(300))
    preconditions: Mapped[str] = mapped_column(Text, default="", server_default="")
    steps: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list, server_default="[]")
    priority: Mapped[Priority] = mapped_column(_text_enum(Priority, "tf_priority"))
    suite_name: Mapped[str] = mapped_column(String(200), default="", server_default="")
    status: Mapped[ResultStatus] = mapped_column(
        _text_enum(ResultStatus, "tf_result_status"), default=ResultStatus.UNTESTED
    )
    # {"<step id>": "passed" | "failed" | "blocked"}: optional per-step outcomes.
    step_results: Mapped[dict[str, str]] = mapped_column(JSONB, default=dict, server_default="{}")
    note: Mapped[str] = mapped_column(Text, default="", server_default="")
    executed_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("app_users.id", ondelete="SET NULL")
    )
    executed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Imported results (M17): the tool's test id, file:line, browser project, failure details.
    external_id: Mapped[str | None] = mapped_column(String(200))
    location: Mapped[str] = mapped_column(String(300), default="", server_default="")
    browser: Mapped[str] = mapped_column(String(100), default="", server_default="")
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    retries: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    flaky: Mapped[bool] = mapped_column(default=False, server_default="false")
    signature: Mapped[str | None] = mapped_column(String(16))
    # Paths of screenshots, traces and videos as text only; never opened by the server.
    attachments: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, default=list, server_default="[]"
    )


class DefectSeverity(enum.StrEnum):
    """How bad the effect is (set by the tester). Priority says how soon to fix it."""

    TRIVIAL = "trivial"
    MINOR = "minor"
    MAJOR = "major"
    CRITICAL = "critical"


class DefectStatus(enum.StrEnum):
    DRAFT = "draft"  # proposed by an import or agent; needs approval (M17)
    NEW = "new"
    OPEN = "open"  # accepted in triage
    IN_PROGRESS = "in_progress"
    FIXED = "fixed"  # developer says fixed; waits for a tester
    VERIFIED = "verified"  # a tester confirmed the fix
    CLOSED = "closed"
    REJECTED = "rejected"  # not a bug, cannot reproduce, or duplicate
    DEFERRED = "deferred"


class Defect(_Timestamps, Base):
    """A bug report in a project, numbered per project (DEF-1, DEF-2, ...)."""

    __tablename__ = "tf_defects"
    __table_args__ = (
        UniqueConstraint("workspace_id", "id"),
        UniqueConstraint("project_id", "number"),
        ForeignKeyConstraint(
            ["workspace_id", "project_id"],
            ["tf_projects.workspace_id", "tf_projects.id"],
            ondelete="CASCADE",
        ),
        # The assignee must be a member of the workspace; leaving it clears the assignee.
        ForeignKeyConstraint(
            ["workspace_id", "assignee_id"],
            ["app_memberships.workspace_id", "app_memberships.user_id"],
            ondelete="SET NULL (assignee_id)",
        ),
        ForeignKeyConstraint(
            ["workspace_id", "test_case_id"],
            ["tf_test_cases.workspace_id", "tf_test_cases.id"],
            ondelete="SET NULL (test_case_id)",
        ),
        ForeignKeyConstraint(
            ["workspace_id", "test_result_id"],
            ["tf_test_results.workspace_id", "tf_test_results.id"],
            ondelete="SET NULL (test_result_id)",
        ),
        ForeignKeyConstraint(
            ["workspace_id", "duplicate_of_id"],
            ["tf_defects.workspace_id", "tf_defects.id"],
            ondelete="SET NULL (duplicate_of_id)",
        ),
        Index("ix_tf_defects_project", "workspace_id", "project_id", "status"),
        Index("ix_tf_defects_result", "workspace_id", "test_result_id"),
        Index("ix_tf_defects_signature", "workspace_id", "project_id", "signature"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID]
    project_id: Mapped[uuid.UUID]
    number: Mapped[int] = mapped_column(Integer)
    title: Mapped[str] = mapped_column(String(300))
    description: Mapped[str] = mapped_column(Text, default="", server_default="")
    steps_to_reproduce: Mapped[str] = mapped_column(Text, default="", server_default="")
    expected_result: Mapped[str] = mapped_column(Text, default="", server_default="")
    actual_result: Mapped[str] = mapped_column(Text, default="", server_default="")
    environment: Mapped[str] = mapped_column(String(200), default="", server_default="")
    severity: Mapped[DefectSeverity] = mapped_column(
        _text_enum(DefectSeverity, "tf_defect_severity"), default=DefectSeverity.MINOR
    )
    priority: Mapped[Priority] = mapped_column(
        _text_enum(Priority, "tf_priority"), default=Priority.MEDIUM
    )
    status: Mapped[DefectStatus] = mapped_column(
        _text_enum(DefectStatus, "tf_defect_status"), default=DefectStatus.NEW
    )
    reported_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("app_users.id", ondelete="SET NULL")
    )
    assignee_id: Mapped[uuid.UUID | None]
    test_case_id: Mapped[uuid.UUID | None]
    test_result_id: Mapped[uuid.UUID | None]
    duplicate_of_id: Mapped[uuid.UUID | None]
    source: Mapped[str] = mapped_column(String(20), default="manual", server_default="manual")
    # Deterministic failure signature from an import (M17), used to group repeats.
    signature: Mapped[str | None] = mapped_column(String(64))
    fixed_in: Mapped[str] = mapped_column(String(100), default="", server_default="")
    verified_in: Mapped[str] = mapped_column(String(100), default="", server_default="")
    resolution_note: Mapped[str] = mapped_column(Text, default="", server_default="")
    reopen_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AttachmentKind(enum.StrEnum):
    IMAGE = "image"  # PNG screenshot
    LOG = "log"  # UTF-8 text excerpt


class DefectAttachment(Base):
    """Evidence on a defect: a PNG screenshot or a text log excerpt, stored in the database."""

    __tablename__ = "tf_defect_attachments"
    __table_args__ = (
        ForeignKeyConstraint(
            ["workspace_id", "defect_id"],
            ["tf_defects.workspace_id", "tf_defects.id"],
            ondelete="CASCADE",
        ),
        CheckConstraint("size_bytes = octet_length(data)", name="size_matches"),
        Index("ix_tf_defect_attachments_defect", "workspace_id", "defect_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID]
    defect_id: Mapped[uuid.UUID]
    kind: Mapped[AttachmentKind] = mapped_column(_text_enum(AttachmentKind, "tf_attachment_kind"))
    filename: Mapped[str] = mapped_column(String(200))
    size_bytes: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String(64))
    width: Mapped[int | None] = mapped_column(Integer)
    height: Mapped[int | None] = mapped_column(Integer)
    data: Mapped[bytes] = deferred(mapped_column(LargeBinary, nullable=False))
    uploaded_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("app_users.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class LearningAttempt(Base):
    """One graded attempt at a Learning Lab mission: the answers and the grader's verdict."""

    __tablename__ = "tf_learning_attempts"
    __table_args__ = (
        Index("ix_tf_learning_attempts_user", "workspace_id", "user_id", "mission_id"),
        CheckConstraint("score BETWEEN 0 AND 100", name="score_range"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("app_workspaces.id", ondelete="CASCADE")
    )
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("app_users.id", ondelete="CASCADE"))
    mission_id: Mapped[str] = mapped_column(String(60))
    answers: Mapped[dict[str, Any]] = mapped_column(JSONB)
    score: Mapped[int] = mapped_column(Integer)
    passed: Mapped[bool]
    criteria: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


# ---------- project documents (ADR 0042) ----------

# Heading (A) outranks body text (B) in document search.
PASSAGE_SEARCH = (
    "setweight(to_tsvector('english'::regconfig, heading), 'A') || "
    "setweight(to_tsvector('english'::regconfig, content), 'B')"
)


class Document(_Timestamps, Base):
    """A project document (requirements, specs, notes). Its content lives in versions."""

    __tablename__ = "tf_documents"
    __table_args__ = (
        UniqueConstraint("workspace_id", "id"),
        UniqueConstraint("project_id", "title"),
        ForeignKeyConstraint(
            ["workspace_id", "project_id"],
            ["tf_projects.workspace_id", "tf_projects.id"],
            ondelete="CASCADE",
        ),
        Index("ix_tf_documents_project", "workspace_id", "project_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID]
    project_id: Mapped[uuid.UUID]
    title: Mapped[str] = mapped_column(String(200))
    # The version number search and readers use by default (the newest one).
    current_version: Mapped[int] = mapped_column(Integer, default=1)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("app_users.id", ondelete="SET NULL")
    )


class DocumentVersion(Base):
    """One uploaded file of a document, kept as it was uploaded, with its extracted text."""

    __tablename__ = "tf_document_versions"
    __table_args__ = (
        UniqueConstraint("workspace_id", "id"),
        UniqueConstraint("document_id", "number"),
        ForeignKeyConstraint(
            ["workspace_id", "document_id"],
            ["tf_documents.workspace_id", "tf_documents.id"],
            ondelete="CASCADE",
        ),
        CheckConstraint("size_bytes = octet_length(data)", name="size_matches"),
        Index("ix_tf_document_versions_document", "workspace_id", "document_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID]
    document_id: Mapped[uuid.UUID]
    number: Mapped[int] = mapped_column(Integer)
    filename: Mapped[str] = mapped_column(String(200))
    format: Mapped[str] = mapped_column(String(10))
    size_bytes: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String(64))
    char_count: Mapped[int] = mapped_column(Integer)
    passage_count: Mapped[int] = mapped_column(Integer)
    truncated: Mapped[bool]
    note: Mapped[str] = mapped_column(String(300), default="", server_default="")
    data: Mapped[bytes] = deferred(mapped_column(LargeBinary, nullable=False))
    uploaded_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("app_users.id", ondelete="SET NULL")
    )
    uploaded_by_actor: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("app_actors.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class DocumentPassage(Base):
    """A citable piece of a version's text, with where it came from ("page 3, lines 4-18")."""

    __tablename__ = "tf_document_passages"
    __table_args__ = (
        UniqueConstraint("version_id", "ordinal"),
        ForeignKeyConstraint(
            ["workspace_id", "version_id"],
            ["tf_document_versions.workspace_id", "tf_document_versions.id"],
            ondelete="CASCADE",
        ),
        Index("ix_tf_document_passages_document", "workspace_id", "document_id", "version_number"),
        Index("ix_tf_document_passages_search", "search", postgresql_using="gin"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID]
    version_id: Mapped[uuid.UUID]
    # Copied from the version so search can filter without a join.
    document_id: Mapped[uuid.UUID]
    version_number: Mapped[int] = mapped_column(Integer)
    ordinal: Mapped[int] = mapped_column(Integer)
    locator: Mapped[str] = mapped_column(String(120))
    heading: Mapped[str] = mapped_column(String(200), default="", server_default="")
    content: Mapped[str] = mapped_column(Text)
    search: Mapped[str] = mapped_column(TSVECTOR, Computed(PASSAGE_SEARCH, persisted=True))
