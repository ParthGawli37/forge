"""chat imports: files, unsure items and the user's names in a chat

Revision ID: 17f96d23b1c1
Revises: c5e15ec91e51
Create Date: 2026-12-27 17:37:50.491598+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from forge_core.db import disable_workspace_rls_sql, enable_workspace_rls_sql

revision: str = "17f96d23b1c1"
down_revision: str | Sequence[str] | None = "c5e15ec91e51"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "core_watch_files",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("item_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("path", sa.String(length=500), nullable=False),
        sa.Column("size", sa.BigInteger(), nullable=False),
        sa.Column("text", sa.Text(), server_default="", nullable=False),
        sa.ForeignKeyConstraint(
            ["workspace_id", "item_id"],
            ["core_watch_items.workspace_id", "core_watch_items.id"],
            name=op.f("fk_core_watch_files_workspace_id_item_id_core_watch_items"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_core_watch_files")),
        sa.UniqueConstraint("item_id", name=op.f("uq_core_watch_files_item_id")),
    )
    op.create_index(
        "ix_core_watch_files_workspace", "core_watch_files", ["workspace_id"], unique=False
    )
    op.add_column(
        "core_watch_items",
        sa.Column("review", sa.String(length=10), server_default="", nullable=False),
    )
    op.add_column(
        "core_watch_items", sa.Column("due_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.create_check_constraint(
        op.f("ck_core_watch_items_review"),
        "core_watch_items",
        "review IN ('', 'open', 'kept', 'dismissed')",
    )
    op.create_index(
        "ix_core_watch_items_open",
        "core_watch_items",
        ["workspace_id"],
        unique=False,
        postgresql_where=sa.text("review = 'open'"),
    )
    op.add_column(
        "core_watch_sources",
        sa.Column("me", sa.String(length=200), server_default="", nullable=False),
    )
    for statement in enable_workspace_rls_sql("core_watch_files"):
        op.execute(statement)


def downgrade() -> None:
    for statement in disable_workspace_rls_sql("core_watch_files"):
        op.execute(statement)
    op.drop_column("core_watch_sources", "me")
    op.drop_index(
        "ix_core_watch_items_open",
        table_name="core_watch_items",
        postgresql_where=sa.text("review = 'open'"),
    )
    op.drop_column("core_watch_items", "due_at")
    op.drop_column("core_watch_items", "review")
    op.drop_index("ix_core_watch_files_workspace", table_name="core_watch_files")
    op.drop_table("core_watch_files")
