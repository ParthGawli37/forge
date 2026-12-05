"""core activity events and time entries

Timeline of work per user and workspace (with XP and a dedupe key for one-off rewards) and
optional manual time entries. Both are workspace-owned, so both get row level security.

Revision ID: 94a026d019e1
Revises: 862f4f4ef842
Create Date: 2026-12-05 17:35:03.021870+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from forge_core.db import disable_workspace_rls_sql, enable_workspace_rls_sql

revision: str = "94a026d019e1"
down_revision: str | Sequence[str] | None = "862f4f4ef842"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

RLS_TABLES = ("core_activity_events", "core_time_entries")


def upgrade() -> None:
    op.create_table(
        "core_activity_events",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("seq", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(length=60), nullable=False),
        sa.Column("title", sa.String(length=300), nullable=False),
        sa.Column("subject_type", sa.String(length=40), nullable=False),
        sa.Column("subject_id", sa.Uuid(), nullable=False),
        sa.Column("scope_id", sa.Uuid(), nullable=True),
        sa.Column("xp", sa.Integer(), nullable=False),
        sa.Column("dedupe_key", sa.String(length=120), nullable=True),
        sa.Column(
            "details", postgresql.JSONB(astext_type=sa.Text()), server_default="{}", nullable=False
        ),
        sa.Column(
            "occurred_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("xp >= 0", name=op.f("ck_core_activity_events_xp")),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["app_users.id"],
            name=op.f("fk_core_activity_events_user_id_app_users"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["app_workspaces.id"],
            name=op.f("fk_core_activity_events_workspace_id_app_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_core_activity_events")),
        sa.UniqueConstraint("seq", name=op.f("uq_core_activity_events_seq")),
        sa.UniqueConstraint(
            "workspace_id",
            "dedupe_key",
            name=op.f("uq_core_activity_events_workspace_id_dedupe_key"),
        ),
    )
    op.create_index(
        "ix_core_activity_events_scope_time",
        "core_activity_events",
        ["workspace_id", "scope_id", "occurred_at"],
        unique=False,
    )
    op.create_index(
        "ix_core_activity_events_user_time",
        "core_activity_events",
        ["workspace_id", "user_id", "occurred_at"],
        unique=False,
    )
    op.create_table(
        "core_time_entries",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("scope_id", sa.Uuid(), nullable=True),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("minutes", sa.Integer(), nullable=False),
        sa.Column("category", sa.String(length=40), nullable=False),
        sa.Column("note", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "minutes > 0 AND minutes <= 1440", name=op.f("ck_core_time_entries_minutes")
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["app_users.id"],
            name=op.f("fk_core_time_entries_user_id_app_users"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["app_workspaces.id"],
            name=op.f("fk_core_time_entries_workspace_id_app_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_core_time_entries")),
    )
    op.create_index(
        "ix_core_time_entries_user_day",
        "core_time_entries",
        ["workspace_id", "user_id", "day"],
        unique=False,
    )
    for table in RLS_TABLES:
        for statement in enable_workspace_rls_sql(table):
            op.execute(statement)


def downgrade() -> None:
    for table in RLS_TABLES:
        for statement in disable_workspace_rls_sql(table):
            op.execute(statement)
    op.drop_index("ix_core_time_entries_user_day", table_name="core_time_entries")
    op.drop_table("core_time_entries")
    op.drop_index("ix_core_activity_events_user_time", table_name="core_activity_events")
    op.drop_index("ix_core_activity_events_scope_time", table_name="core_activity_events")
    op.drop_table("core_activity_events")
