"""task lists: send checklist lines to a list in the user's task app

``core_claim_task_lists`` is SECURITY DEFINER for the same reason as ``core_claim_watch_sources``:
it only books the next sync and says which workspaces are due.

Revision ID: 7fd372cbcb40
Revises: 17f96d23b1c1
Create Date: 2026-12-28 12:14:13.557608+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from forge_core.db import disable_workspace_rls_sql, enable_workspace_rls_sql

CLAIM_FUNCTION = """
CREATE FUNCTION core_claim_task_lists(every_seconds integer, max_rows integer)
RETURNS TABLE (workspace_id uuid)
LANGUAGE sql
SECURITY DEFINER
SET search_path = pg_catalog, public
AS $$
    UPDATE core_task_lists AS t
       SET next_sync_at = now() + make_interval(secs => GREATEST(every_seconds, 30))
     WHERE t.workspace_id IN (
           SELECT c.workspace_id
             FROM core_task_lists AS c
            WHERE c.next_sync_at <= now()
            ORDER BY c.next_sync_at
            LIMIT LEAST(GREATEST(max_rows, 1), 50)
              FOR UPDATE SKIP LOCKED)
    RETURNING t.workspace_id
$$
"""

revision: str = "7fd372cbcb40"
down_revision: str | Sequence[str] | None = "17f96d23b1c1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "core_task_lists",
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("list_id", sa.String(length=40), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("with_text", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("last_error", sa.String(length=300), nullable=True),
        sa.Column("synced_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "next_sync_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["app_workspaces.id"],
            name=op.f("fk_core_task_lists_workspace_id_app_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("workspace_id", name=op.f("pk_core_task_lists")),
    )
    op.add_column(
        "core_checklist_items", sa.Column("task_list_id", sa.String(length=40), nullable=True)
    )
    op.add_column("core_checklist_items", sa.Column("task_id", sa.String(length=40), nullable=True))
    op.add_column(
        "core_checklist_items",
        sa.Column("task_url", sa.String(length=500), server_default="", nullable=False),
    )
    op.add_column(
        "core_checklist_items",
        sa.Column("task_done", sa.Boolean(), server_default=sa.text("false"), nullable=False),
    )
    op.add_column(
        "core_checklist_items", sa.Column("task_sent_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.create_index(
        "ix_core_checklist_items_task",
        "core_checklist_items",
        ["workspace_id", "task_id"],
        unique=False,
    )
    for statement in enable_workspace_rls_sql("core_task_lists"):
        op.execute(statement)
    op.execute(CLAIM_FUNCTION)


def downgrade() -> None:
    op.execute("DROP FUNCTION core_claim_task_lists(integer, integer)")
    for statement in disable_workspace_rls_sql("core_task_lists"):
        op.execute(statement)
    op.drop_index("ix_core_checklist_items_task", table_name="core_checklist_items")
    op.drop_column("core_checklist_items", "task_sent_at")
    op.drop_column("core_checklist_items", "task_done")
    op.drop_column("core_checklist_items", "task_url")
    op.drop_column("core_checklist_items", "task_id")
    op.drop_column("core_checklist_items", "task_list_id")
    op.drop_table("core_task_lists")
