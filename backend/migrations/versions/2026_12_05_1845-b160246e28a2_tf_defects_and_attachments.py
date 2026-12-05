"""tf defects and attachments

Defects (numbered per project, with a life cycle, verification build and links to the failed
test result) and their evidence (PNG screenshots, text log excerpts). Both tables are
workspace-owned, with row level security.

Revision ID: b160246e28a2
Revises: 44610ab05f07
Create Date: 2026-12-05 18:45:39.089881+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from forge_core.db import disable_workspace_rls_sql, enable_workspace_rls_sql

revision: str = "b160246e28a2"
down_revision: str | Sequence[str] | None = "44610ab05f07"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

RLS_TABLES = ("tf_defects", "tf_defect_attachments")


def upgrade() -> None:
    op.create_table(
        "tf_defects",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("number", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(length=300), nullable=False),
        sa.Column("description", sa.Text(), server_default="", nullable=False),
        sa.Column("steps_to_reproduce", sa.Text(), server_default="", nullable=False),
        sa.Column("expected_result", sa.Text(), server_default="", nullable=False),
        sa.Column("actual_result", sa.Text(), server_default="", nullable=False),
        sa.Column("environment", sa.String(length=200), server_default="", nullable=False),
        sa.Column(
            "severity",
            sa.Enum(
                "trivial",
                "minor",
                "major",
                "critical",
                name="tf_defect_severity",
                native_enum=False,
                create_constraint=True,
                length=20,
            ),
            nullable=False,
        ),
        sa.Column(
            "priority",
            sa.Enum(
                "low",
                "medium",
                "high",
                "critical",
                name="tf_priority",
                native_enum=False,
                create_constraint=True,
                length=20,
            ),
            nullable=False,
        ),
        sa.Column(
            "status",
            sa.Enum(
                "draft",
                "new",
                "open",
                "in_progress",
                "fixed",
                "verified",
                "closed",
                "rejected",
                "deferred",
                name="tf_defect_status",
                native_enum=False,
                create_constraint=True,
                length=20,
            ),
            nullable=False,
        ),
        sa.Column("reported_by", sa.Uuid(), nullable=True),
        sa.Column("assignee_id", sa.Uuid(), nullable=True),
        sa.Column("test_case_id", sa.Uuid(), nullable=True),
        sa.Column("test_result_id", sa.Uuid(), nullable=True),
        sa.Column("duplicate_of_id", sa.Uuid(), nullable=True),
        sa.Column("source", sa.String(length=20), server_default="manual", nullable=False),
        sa.Column("signature", sa.String(length=64), nullable=True),
        sa.Column("fixed_in", sa.String(length=100), server_default="", nullable=False),
        sa.Column("verified_in", sa.String(length=100), server_default="", nullable=False),
        sa.Column("resolution_note", sa.Text(), server_default="", nullable=False),
        sa.Column("reopen_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["reported_by"],
            ["app_users.id"],
            name=op.f("fk_tf_defects_reported_by_app_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id", "assignee_id"],
            ["app_memberships.workspace_id", "app_memberships.user_id"],
            name=op.f("fk_tf_defects_workspace_id_assignee_id_app_memberships"),
            ondelete="SET NULL (assignee_id)",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id", "duplicate_of_id"],
            ["tf_defects.workspace_id", "tf_defects.id"],
            name=op.f("fk_tf_defects_workspace_id_duplicate_of_id_tf_defects"),
            ondelete="SET NULL (duplicate_of_id)",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id", "project_id"],
            ["tf_projects.workspace_id", "tf_projects.id"],
            name=op.f("fk_tf_defects_workspace_id_project_id_tf_projects"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id", "test_case_id"],
            ["tf_test_cases.workspace_id", "tf_test_cases.id"],
            name=op.f("fk_tf_defects_workspace_id_test_case_id_tf_test_cases"),
            ondelete="SET NULL (test_case_id)",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id", "test_result_id"],
            ["tf_test_results.workspace_id", "tf_test_results.id"],
            name=op.f("fk_tf_defects_workspace_id_test_result_id_tf_test_results"),
            ondelete="SET NULL (test_result_id)",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_tf_defects")),
        sa.UniqueConstraint("project_id", "number", name=op.f("uq_tf_defects_project_id_number")),
        sa.UniqueConstraint("workspace_id", "id", name=op.f("uq_tf_defects_workspace_id_id")),
    )
    op.create_index(
        "ix_tf_defects_project",
        "tf_defects",
        ["workspace_id", "project_id", "status"],
        unique=False,
    )
    op.create_index(
        "ix_tf_defects_result", "tf_defects", ["workspace_id", "test_result_id"], unique=False
    )
    op.create_table(
        "tf_defect_attachments",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("defect_id", sa.Uuid(), nullable=False),
        sa.Column(
            "kind",
            sa.Enum(
                "image",
                "log",
                name="tf_attachment_kind",
                native_enum=False,
                create_constraint=True,
                length=20,
            ),
            nullable=False,
        ),
        sa.Column("filename", sa.String(length=200), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("width", sa.Integer(), nullable=True),
        sa.Column("height", sa.Integer(), nullable=True),
        sa.Column("data", sa.LargeBinary(), nullable=False),
        sa.Column("uploaded_by", sa.Uuid(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "size_bytes = octet_length(data)", name=op.f("ck_tf_defect_attachments_size_matches")
        ),
        sa.ForeignKeyConstraint(
            ["uploaded_by"],
            ["app_users.id"],
            name=op.f("fk_tf_defect_attachments_uploaded_by_app_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id", "defect_id"],
            ["tf_defects.workspace_id", "tf_defects.id"],
            name=op.f("fk_tf_defect_attachments_workspace_id_defect_id_tf_defects"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_tf_defect_attachments")),
    )
    op.create_index(
        "ix_tf_defect_attachments_defect",
        "tf_defect_attachments",
        ["workspace_id", "defect_id"],
        unique=False,
    )
    for table in RLS_TABLES:
        for statement in enable_workspace_rls_sql(table):
            op.execute(statement)


def downgrade() -> None:
    for table in RLS_TABLES:
        for statement in disable_workspace_rls_sql(table):
            op.execute(statement)
    op.drop_index("ix_tf_defect_attachments_defect", table_name="tf_defect_attachments")
    op.drop_table("tf_defect_attachments")
    op.drop_index("ix_tf_defects_result", table_name="tf_defects")
    op.drop_index("ix_tf_defects_project", table_name="tf_defects")
    op.drop_table("tf_defects")
