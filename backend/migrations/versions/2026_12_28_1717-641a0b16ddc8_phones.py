"""phones: the owner's own phone passes on new WhatsApp messages

Revision ID: 641a0b16ddc8
Revises: aec9bff75095
Create Date: 2026-12-28 17:17:42.510195+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from forge_core.db import disable_workspace_rls_sql, enable_workspace_rls_sql

revision: str = "641a0b16ddc8"
down_revision: str | Sequence[str] | None = "aec9bff75095"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "core_phones",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("me", sa.String(length=200), nullable=False),
        sa.Column("counter", sa.BigInteger(), server_default="0", nullable=False),
        sa.Column("seen_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["app_users.id"],
            name=op.f("fk_core_phones_created_by_app_users"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["app_workspaces.id"],
            name=op.f("fk_core_phones_workspace_id_app_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_core_phones")),
    )
    op.create_index("ix_core_phones_workspace", "core_phones", ["workspace_id"], unique=False)
    for statement in enable_workspace_rls_sql("core_phones"):
        op.execute(statement)


def downgrade() -> None:
    for statement in disable_workspace_rls_sql("core_phones"):
        op.execute(statement)
    op.drop_index("ix_core_phones_workspace", table_name="core_phones")
    op.drop_table("core_phones")
