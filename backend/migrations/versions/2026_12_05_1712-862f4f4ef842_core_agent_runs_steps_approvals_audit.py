"""FORGE CORE agent runtime: runs, steps, generic approval requests and audit events, with RLS

Revision ID: 862f4f4ef842
Revises: d84c077cb236
Create Date: 2026-12-05 17:12:35.223251+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from forge_core.db import disable_workspace_rls_sql, enable_workspace_rls_sql

RLS_TABLES = (
    "core_agent_runs",
    "core_agent_steps",
    "core_approval_requests",
    "core_audit_events",
)

revision: str = "862f4f4ef842"
down_revision: str | Sequence[str] | None = "d84c077cb236"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "core_agent_runs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("task", sa.String(length=60), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("params", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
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
        sa.CheckConstraint(
            "status IN ('running', 'awaiting_approval', 'succeeded', 'failed', "
            "'rejected', 'cancelled')",
            name=op.f("ck_core_agent_runs_status"),
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["app_users.id"],
            name=op.f("fk_core_agent_runs_created_by_app_users"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["app_workspaces.id"],
            name=op.f("fk_core_agent_runs_workspace_id_app_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_core_agent_runs")),
        sa.UniqueConstraint("workspace_id", "id", name=op.f("uq_core_agent_runs_workspace_id_id")),
    )
    op.create_index(
        "ix_core_agent_runs_recent", "core_agent_runs", ["workspace_id", "created_at"], unique=False
    )
    op.create_table(
        "core_approval_requests",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("subject_type", sa.String(length=40), nullable=False),
        sa.Column("subject_id", sa.Uuid(), nullable=False),
        sa.Column("requested_by", sa.Uuid(), nullable=True),
        sa.Column("preview", sa.Text(), nullable=False),
        sa.Column(
            "details", postgresql.JSONB(astext_type=sa.Text()), server_default="{}", nullable=False
        ),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("decided_by", sa.Uuid(), nullable=True),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'approved', 'rejected')",
            name=op.f("ck_core_approval_requests_status"),
        ),
        sa.ForeignKeyConstraint(
            ["decided_by"],
            ["app_users.id"],
            name=op.f("fk_core_approval_requests_decided_by_app_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["requested_by"],
            ["app_users.id"],
            name=op.f("fk_core_approval_requests_requested_by_app_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["app_workspaces.id"],
            name=op.f("fk_core_approval_requests_workspace_id_app_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_core_approval_requests")),
    )
    op.create_index(
        "ix_core_approval_requests_subject",
        "core_approval_requests",
        ["workspace_id", "subject_id"],
        unique=False,
    )
    op.create_table(
        "core_audit_events",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("seq", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("actor_id", sa.Uuid(), nullable=True),
        sa.Column("action", sa.String(length=60), nullable=False),
        sa.Column("subject_type", sa.String(length=40), nullable=False),
        sa.Column("subject_id", sa.Uuid(), nullable=False),
        sa.Column(
            "details", postgresql.JSONB(astext_type=sa.Text()), server_default="{}", nullable=False
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["actor_id"],
            ["app_users.id"],
            name=op.f("fk_core_audit_events_actor_id_app_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["app_workspaces.id"],
            name=op.f("fk_core_audit_events_workspace_id_app_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_core_audit_events")),
        sa.UniqueConstraint("seq", name=op.f("uq_core_audit_events_seq")),
    )
    op.create_index(
        "ix_core_audit_events_subject",
        "core_audit_events",
        ["workspace_id", "subject_id"],
        unique=False,
    )
    op.create_table(
        "core_agent_steps",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("ordinal", sa.Integer(), nullable=False),
        sa.Column("tool", sa.String(length=60), nullable=False),
        sa.Column("why", sa.String(length=300), nullable=False),
        sa.Column("writes", sa.Boolean(), nullable=False),
        sa.Column("args", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("summary", sa.Text(), nullable=True),
        sa.Column("output", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.CheckConstraint(
            "status IN ('pending', 'awaiting_approval', 'succeeded', 'failed', 'skipped')",
            name=op.f("ck_core_agent_steps_status"),
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id", "run_id"],
            ["core_agent_runs.workspace_id", "core_agent_runs.id"],
            name=op.f("fk_core_agent_steps_workspace_id_run_id_core_agent_runs"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["app_workspaces.id"],
            name=op.f("fk_core_agent_steps_workspace_id_app_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_core_agent_steps")),
        sa.UniqueConstraint("run_id", "ordinal", name=op.f("uq_core_agent_steps_run_id_ordinal")),
    )
    for table in RLS_TABLES:
        for statement in enable_workspace_rls_sql(table):
            op.execute(statement)


def downgrade() -> None:
    for table in RLS_TABLES:
        for statement in disable_workspace_rls_sql(table):
            op.execute(statement)
    op.drop_table("core_agent_steps")
    op.drop_index("ix_core_audit_events_subject", table_name="core_audit_events")
    op.drop_table("core_audit_events")
    op.drop_index("ix_core_approval_requests_subject", table_name="core_approval_requests")
    op.drop_table("core_approval_requests")
    op.drop_index("ix_core_agent_runs_recent", table_name="core_agent_runs")
    op.drop_table("core_agent_runs")
