"""daily monitor: watched sources, their items and the checklist

``core_claim_watch_sources`` is SECURITY DEFINER so the poller, connected as the non-owner
runtime role, can find due sources across workspaces. It only books the next check and returns
what the check needs; results are stored with RLS scoped to the workspace.

Revision ID: c5e15ec91e51
Revises: 7c1f0a92de34
Create Date: 2026-12-27 17:11:50.612524+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from forge_core.db import disable_workspace_rls_sql, enable_workspace_rls_sql

RLS_TABLES = ("core_watch_sources", "core_watch_items", "core_checklist_items")

CLAIM_FUNCTION = """
CREATE FUNCTION core_claim_watch_sources(source_kind text, every_seconds integer, max_rows integer)
RETURNS TABLE (workspace_id uuid, source_id uuid, name text, checked_until timestamptz)
LANGUAGE sql
SECURITY DEFINER
SET search_path = pg_catalog, public
AS $$
    UPDATE core_watch_sources AS s
       SET next_check_at = now() + make_interval(secs => GREATEST(every_seconds, 60))
     WHERE s.id IN (
           SELECT c.id
             FROM core_watch_sources AS c
            WHERE c.kind = source_kind AND c.next_check_at <= now()
            ORDER BY c.next_check_at
            LIMIT LEAST(GREATEST(max_rows, 1), 50)
              FOR UPDATE SKIP LOCKED)
    RETURNING s.workspace_id, s.id, s.name::text, s.checked_until
$$
"""

revision: str = "c5e15ec91e51"
down_revision: str | Sequence[str] | None = "7c1f0a92de34"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "core_watch_sources",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(length=20), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("status", sa.String(length=10), server_default="waiting", nullable=False),
        sa.Column("last_error", sa.String(length=300), nullable=True),
        sa.Column("checked_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "next_check_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('waiting', 'ok', 'partial', 'error')",
            name=op.f("ck_core_watch_sources_status"),
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["app_users.id"],
            name=op.f("fk_core_watch_sources_created_by_app_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["app_workspaces.id"],
            name=op.f("fk_core_watch_sources_workspace_id_app_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_core_watch_sources")),
        sa.UniqueConstraint(
            "workspace_id", "id", name=op.f("uq_core_watch_sources_workspace_id_id")
        ),
        sa.UniqueConstraint(
            "workspace_id",
            "kind",
            "name",
            name=op.f("uq_core_watch_sources_workspace_id_kind_name"),
        ),
    )
    op.create_index(
        "ix_core_watch_sources_due", "core_watch_sources", ["next_check_at"], unique=False
    )
    op.create_table(
        "core_watch_items",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("source_id", sa.Uuid(), nullable=False),
        sa.Column("external_id", sa.String(length=200), nullable=False),
        sa.Column("kind", sa.String(length=20), nullable=False),
        sa.Column("action", sa.String(length=30), nullable=False),
        sa.Column("title", sa.String(length=300), nullable=False),
        sa.Column("body", sa.Text(), server_default="", nullable=False),
        sa.Column("author", sa.String(length=100), server_default="", nullable=False),
        sa.Column("url", sa.String(length=500), server_default="", nullable=False),
        sa.Column("topic", sa.String(length=100), server_default="", nullable=False),
        sa.Column("reason", sa.String(length=100), server_default="", nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["workspace_id", "source_id"],
            ["core_watch_sources.workspace_id", "core_watch_sources.id"],
            name=op.f("fk_core_watch_items_workspace_id_source_id_core_watch_sources"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_core_watch_items")),
        sa.UniqueConstraint(
            "source_id", "external_id", name=op.f("uq_core_watch_items_source_id_external_id")
        ),
        sa.UniqueConstraint("workspace_id", "id", name=op.f("uq_core_watch_items_workspace_id_id")),
    )
    op.create_index(
        "ix_core_watch_items_time",
        "core_watch_items",
        ["workspace_id", "occurred_at"],
        unique=False,
    )
    op.create_table(
        "core_checklist_items",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("watch_item_id", sa.Uuid(), nullable=True),
        sa.Column("title", sa.String(length=300), nullable=False),
        sa.Column("due_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("done_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id", "watch_item_id"],
            ["core_watch_items.workspace_id", "core_watch_items.id"],
            name=op.f("fk_core_checklist_items_workspace_id_watch_item_id_core_watch_items"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["app_workspaces.id"],
            name=op.f("fk_core_checklist_items_workspace_id_app_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_core_checklist_items")),
        sa.UniqueConstraint("watch_item_id", name=op.f("uq_core_checklist_items_watch_item_id")),
    )
    op.create_index(
        "ix_core_checklist_items_open",
        "core_checklist_items",
        ["workspace_id", "done_at"],
        unique=False,
    )
    for table in RLS_TABLES:
        for statement in enable_workspace_rls_sql(table):
            op.execute(statement)
    op.execute(CLAIM_FUNCTION)


def downgrade() -> None:
    op.execute("DROP FUNCTION core_claim_watch_sources(text, integer, integer)")
    for table in RLS_TABLES:
        for statement in disable_workspace_rls_sql(table):
            op.execute(statement)
    op.drop_index("ix_core_checklist_items_open", table_name="core_checklist_items")
    op.drop_table("core_checklist_items")
    op.drop_index("ix_core_watch_items_time", table_name="core_watch_items")
    op.drop_table("core_watch_items")
    op.drop_index("ix_core_watch_sources_due", table_name="core_watch_sources")
    op.drop_table("core_watch_sources")
