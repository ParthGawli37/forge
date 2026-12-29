"""chat alerts: WhatsApp's alerts on the owner's PC

Revision ID: ac0960267c4f
Revises: cad9442827f1
Create Date: 2026-12-29 05:56:52.298493+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from forge_core.db import disable_workspace_rls_sql, enable_workspace_rls_sql

OWNER_FUNCTION = """
CREATE FUNCTION core_chat_alerts_owner()
RETURNS TABLE (workspace_id uuid)
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = pg_catalog, public
AS $$ SELECT a.workspace_id FROM core_chat_alerts AS a LIMIT 1 $$
"""

revision: str = "ac0960267c4f"
down_revision: str | Sequence[str] | None = "cad9442827f1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "core_chat_alerts",
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("pc", sa.String(length=10), server_default="this", nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("me", sa.String(length=200), nullable=False),
        sa.Column("heard_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("seen_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("link_open", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("last_alert_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "gaps", postgresql.JSONB(astext_type=sa.Text()), server_default="[]", nullable=False
        ),
        sa.Column(
            "chats", postgresql.JSONB(astext_type=sa.Text()), server_default="[]", nullable=False
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["app_users.id"],
            name=op.f("fk_core_chat_alerts_created_by_app_users"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["app_workspaces.id"],
            name=op.f("fk_core_chat_alerts_workspace_id_app_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("workspace_id", name=op.f("pk_core_chat_alerts")),
        sa.UniqueConstraint("pc", name=op.f("uq_core_chat_alerts_pc")),
    )
    op.add_column(
        "core_seen_messages",
        sa.Column("approximate", sa.Boolean(), server_default="false", nullable=False),
    )
    for statement in enable_workspace_rls_sql("core_chat_alerts"):
        op.execute(statement)
    op.execute(OWNER_FUNCTION)


def downgrade() -> None:
    op.execute("DROP FUNCTION core_chat_alerts_owner()")
    for statement in disable_workspace_rls_sql("core_chat_alerts"):
        op.execute(statement)
    op.drop_column("core_seen_messages", "approximate")
    op.drop_table("core_chat_alerts")
