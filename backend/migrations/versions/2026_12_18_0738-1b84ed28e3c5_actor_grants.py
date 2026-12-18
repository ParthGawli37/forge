"""App actor grants: an Owner's allow, ask or deny per actor and capability (ADR 0041).

Revision ID: 1b84ed28e3c5
Revises: cf082051fb1d
Create Date: 2026-12-18 07:38:46.886426+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "1b84ed28e3c5"
down_revision: str | Sequence[str] | None = "cf082051fb1d"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "app_actor_grants",
        sa.Column("actor_id", sa.Uuid(), nullable=False),
        sa.Column("capability", sa.String(length=80), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("decision", sa.String(length=5), nullable=False),
        sa.Column("updated_by", sa.Uuid(), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "decision IN ('allow', 'ask', 'deny')", name=op.f("ck_app_actor_grants_decision")
        ),
        sa.ForeignKeyConstraint(
            ["actor_id"],
            ["app_actors.id"],
            name=op.f("fk_app_actor_grants_actor_id_app_actors"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["app_users.id"],
            name=op.f("fk_app_actor_grants_updated_by_app_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["app_workspaces.id"],
            name=op.f("fk_app_actor_grants_workspace_id_app_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("actor_id", "capability", name=op.f("pk_app_actor_grants")),
    )
    op.create_index(
        op.f("ix_app_actor_grants_workspace_id"), "app_actor_grants", ["workspace_id"], unique=False
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_app_actor_grants_workspace_id"), table_name="app_actor_grants")
    op.drop_table("app_actor_grants")
