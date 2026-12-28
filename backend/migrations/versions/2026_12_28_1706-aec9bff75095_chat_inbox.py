"""chat inbox: read exports from one folder, and remember other messages only by fingerprint

``core_chat_inbox_owner`` is SECURITY DEFINER because the reader runs outside any workspace: it only
says which workspace the folder belongs to.

Revision ID: aec9bff75095
Revises: 7fd372cbcb40
Create Date: 2026-12-28 17:06:53.110741+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from forge_core.db import disable_workspace_rls_sql, enable_workspace_rls_sql

OWNER_FUNCTION = """
CREATE FUNCTION core_chat_inbox_owner()
RETURNS TABLE (workspace_id uuid)
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = pg_catalog, public
AS $$ SELECT b.workspace_id FROM core_chat_inboxes AS b LIMIT 1 $$
"""
TABLES = ("core_chat_inboxes", "core_seen_messages")

revision: str = "aec9bff75095"
down_revision: str | Sequence[str] | None = "7fd372cbcb40"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "core_chat_inboxes",
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("folder", sa.String(length=50), server_default="Inbox", nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("me", sa.String(length=200), nullable=False),
        sa.Column("zone", sa.String(length=64), nullable=False),
        sa.Column("remind_at", sa.Time(), nullable=True),
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "results", postgresql.JSONB(astext_type=sa.Text()), server_default="[]", nullable=False
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["app_users.id"],
            name=op.f("fk_core_chat_inboxes_created_by_app_users"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["app_workspaces.id"],
            name=op.f("fk_core_chat_inboxes_workspace_id_app_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("workspace_id", name=op.f("pk_core_chat_inboxes")),
        sa.UniqueConstraint("folder", name=op.f("uq_core_chat_inboxes_folder")),
    )
    op.create_table(
        "core_seen_messages",
        sa.Column("source_id", sa.Uuid(), nullable=False),
        sa.Column("key", sa.String(length=64), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["workspace_id", "source_id"],
            ["core_watch_sources.workspace_id", "core_watch_sources.id"],
            name=op.f("fk_core_seen_messages_workspace_id_source_id_core_watch_sources"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("source_id", "key", name=op.f("pk_core_seen_messages")),
    )
    op.create_index(
        "ix_core_seen_messages_workspace",
        "core_seen_messages",
        ["workspace_id", "source_id"],
        unique=False,
    )
    for table in TABLES:
        for statement in enable_workspace_rls_sql(table):
            op.execute(statement)
    op.execute(OWNER_FUNCTION)


def downgrade() -> None:
    op.execute("DROP FUNCTION core_chat_inbox_owner()")
    for table in TABLES:
        for statement in disable_workspace_rls_sql(table):
            op.execute(statement)
    op.drop_index("ix_core_seen_messages_workspace", table_name="core_seen_messages")
    op.drop_table("core_seen_messages")
    op.drop_table("core_chat_inboxes")
