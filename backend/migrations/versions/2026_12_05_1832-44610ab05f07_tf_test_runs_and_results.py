"""tf test runs and results

Test runs (executions of a set of cases) and their per-case results, which copy the case so
history survives edits. Both tables are workspace-owned, with row level security.

Revision ID: 44610ab05f07
Revises: 5bed27a010ed
Create Date: 2026-12-05 18:32:52.496977+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from forge_core.db import disable_workspace_rls_sql, enable_workspace_rls_sql

revision: str = "44610ab05f07"
down_revision: str | Sequence[str] | None = "5bed27a010ed"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

RLS_TABLES = ("tf_test_runs", "tf_test_results")


def upgrade() -> None:
    # Results reference a case together with its workspace, so the pair must be unique first.
    op.create_unique_constraint(
        op.f("uq_tf_test_cases_workspace_id_id"), "tf_test_cases", ["workspace_id", "id"]
    )
    op.create_table(
        "tf_test_runs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("environment", sa.String(length=200), server_default="", nullable=False),
        sa.Column(
            "status",
            sa.Enum(
                "open",
                "completed",
                name="tf_test_run_status",
                native_enum=False,
                create_constraint=True,
                length=20,
            ),
            nullable=False,
        ),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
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
            name=op.f("fk_tf_test_runs_created_by_app_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id", "project_id"],
            ["tf_projects.workspace_id", "tf_projects.id"],
            name=op.f("fk_tf_test_runs_workspace_id_project_id_tf_projects"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_tf_test_runs")),
        sa.UniqueConstraint("workspace_id", "id", name=op.f("uq_tf_test_runs_workspace_id_id")),
    )
    op.create_index(
        "ix_tf_test_runs_project",
        "tf_test_runs",
        ["workspace_id", "project_id", "created_at"],
        unique=False,
    )
    op.create_table(
        "tf_test_results",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("test_case_id", sa.Uuid(), nullable=True),
        sa.Column("position", sa.Integer(), nullable=False),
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
        sa.Column("suite_name", sa.String(length=200), server_default="", nullable=False),
        sa.Column(
            "status",
            sa.Enum(
                "untested",
                "passed",
                "failed",
                "blocked",
                "skipped",
                name="tf_result_status",
                native_enum=False,
                create_constraint=True,
                length=20,
            ),
            nullable=False,
        ),
        sa.Column(
            "step_results",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default="{}",
            nullable=False,
        ),
        sa.Column("note", sa.Text(), server_default="", nullable=False),
        sa.Column("executed_by", sa.Uuid(), nullable=True),
        sa.Column("executed_at", sa.DateTime(timezone=True), nullable=True),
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
            ["executed_by"],
            ["app_users.id"],
            name=op.f("fk_tf_test_results_executed_by_app_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id", "run_id"],
            ["tf_test_runs.workspace_id", "tf_test_runs.id"],
            name=op.f("fk_tf_test_results_workspace_id_run_id_tf_test_runs"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id", "test_case_id"],
            ["tf_test_cases.workspace_id", "tf_test_cases.id"],
            name=op.f("fk_tf_test_results_workspace_id_test_case_id_tf_test_cases"),
            ondelete="SET NULL (test_case_id)",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_tf_test_results")),
        sa.UniqueConstraint("run_id", "position", name=op.f("uq_tf_test_results_run_id_position")),
        sa.UniqueConstraint("workspace_id", "id", name=op.f("uq_tf_test_results_workspace_id_id")),
    )
    op.create_index(
        "ix_tf_test_results_run",
        "tf_test_results",
        ["workspace_id", "run_id", "position"],
        unique=False,
    )
    for table in RLS_TABLES:
        for statement in enable_workspace_rls_sql(table):
            op.execute(statement)


def downgrade() -> None:
    for table in RLS_TABLES:
        for statement in disable_workspace_rls_sql(table):
            op.execute(statement)
    op.drop_index("ix_tf_test_results_run", table_name="tf_test_results")
    op.drop_table("tf_test_results")
    op.drop_index("ix_tf_test_runs_project", table_name="tf_test_runs")
    op.drop_table("tf_test_runs")
    op.drop_constraint(op.f("uq_tf_test_cases_workspace_id_id"), "tf_test_cases", type_="unique")
