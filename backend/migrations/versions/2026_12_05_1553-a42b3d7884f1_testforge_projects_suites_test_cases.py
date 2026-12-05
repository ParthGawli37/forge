"""testforge projects suites test cases

Revision ID: a42b3d7884f1
Revises: 86fbc9a823f6
Create Date: 2026-12-05 15:53:28.808847+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from forge_core.db import disable_workspace_rls_sql, enable_workspace_rls_sql

RLS_TABLES = ("tf_projects", "tf_suites", "tf_test_cases")

revision: str = "a42b3d7884f1"
down_revision: str | Sequence[str] | None = "86fbc9a823f6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "tf_projects",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), server_default="", nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=True),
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
            ["created_by"],
            ["app_users.id"],
            name=op.f("fk_tf_projects_created_by_app_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["app_workspaces.id"],
            name=op.f("fk_tf_projects_workspace_id_app_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_tf_projects")),
        sa.UniqueConstraint("workspace_id", "id", name=op.f("uq_tf_projects_workspace_id_id")),
    )
    op.create_index(
        op.f("ix_tf_projects_workspace_id"), "tf_projects", ["workspace_id"], unique=False
    )
    op.create_table(
        "tf_suites",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), server_default="", nullable=False),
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
            ["workspace_id", "project_id"],
            ["tf_projects.workspace_id", "tf_projects.id"],
            name=op.f("fk_tf_suites_workspace_id_project_id_tf_projects"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_tf_suites")),
        sa.UniqueConstraint("workspace_id", "id", name=op.f("uq_tf_suites_workspace_id_id")),
    )
    op.create_index(
        "ix_tf_suites_project", "tf_suites", ["workspace_id", "project_id"], unique=False
    )
    op.create_table(
        "tf_test_cases",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("suite_id", sa.Uuid(), nullable=True),
        sa.Column("title", sa.String(length=300), nullable=False),
        sa.Column("preconditions", sa.Text(), server_default="", nullable=False),
        sa.Column(
            "steps", postgresql.JSONB(astext_type=sa.Text()), server_default="[]", nullable=False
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
                "ready",
                "deprecated",
                name="tf_test_case_status",
                native_enum=False,
                create_constraint=True,
                length=20,
            ),
            nullable=False,
        ),
        sa.Column("created_by", sa.Uuid(), nullable=True),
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
            ["created_by"],
            ["app_users.id"],
            name=op.f("fk_tf_test_cases_created_by_app_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id", "project_id"],
            ["tf_projects.workspace_id", "tf_projects.id"],
            name=op.f("fk_tf_test_cases_workspace_id_project_id_tf_projects"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id", "suite_id"],
            ["tf_suites.workspace_id", "tf_suites.id"],
            name=op.f("fk_tf_test_cases_workspace_id_suite_id_tf_suites"),
            ondelete="SET NULL (suite_id)",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_tf_test_cases")),
    )
    op.create_index(
        "ix_tf_test_cases_project", "tf_test_cases", ["workspace_id", "project_id"], unique=False
    )

    # Row-level security: rows are visible only inside their workspace (MVP ADR-003).
    for table in RLS_TABLES:
        for statement in enable_workspace_rls_sql(table):
            op.execute(statement)


def downgrade() -> None:
    for table in RLS_TABLES:
        for statement in disable_workspace_rls_sql(table):
            op.execute(statement)
    op.drop_index("ix_tf_test_cases_project", table_name="tf_test_cases")
    op.drop_table("tf_test_cases")
    op.drop_index("ix_tf_suites_project", table_name="tf_suites")
    op.drop_table("tf_suites")
    op.drop_index(op.f("ix_tf_projects_workspace_id"), table_name="tf_projects")
    op.drop_table("tf_projects")
