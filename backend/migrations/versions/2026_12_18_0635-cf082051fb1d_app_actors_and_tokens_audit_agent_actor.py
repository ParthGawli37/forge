"""app actors and tokens, audit agent actor

ADR 0040. AI actors and agents (``app_actors``) with hashed bearer tokens
(``app_actor_tokens``). Like memberships these are tenancy machinery read before a workspace is
chosen, so they have no row-level security; the service filters every query by workspace.
Audit events gain the acting agent and the channel it came through.

Revision ID: cf082051fb1d
Revises: 55df0654061b
Create Date: 2026-12-18 06:35:29.464995+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "cf082051fb1d"
down_revision: str | Sequence[str] | None = "55df0654061b"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "app_actors",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(length=20), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("provider", sa.String(length=40), server_default="", nullable=False),
        sa.Column("description", sa.String(length=500), server_default="", nullable=False),
        sa.Column("responsible_user_id", sa.Uuid(), nullable=True),
        sa.Column("disabled_at", sa.DateTime(timezone=True), nullable=True),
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
            "kind IN ('llm_client', 'agent', 'service')", name=op.f("ck_app_actors_kind")
        ),
        sa.ForeignKeyConstraint(
            ["responsible_user_id"],
            ["app_users.id"],
            name=op.f("fk_app_actors_responsible_user_id_app_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["app_workspaces.id"],
            name=op.f("fk_app_actors_workspace_id_app_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_app_actors")),
        sa.UniqueConstraint("workspace_id", "name", name=op.f("uq_app_actors_workspace_id_name")),
    )
    op.create_index(
        op.f("ix_app_actors_workspace_id"), "app_actors", ["workspace_id"], unique=False
    )
    op.create_table(
        "app_actor_tokens",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("actor_id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("token_hash", sa.LargeBinary(length=32), nullable=False),
        sa.Column("prefix", sa.String(length=16), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["actor_id"],
            ["app_actors.id"],
            name=op.f("fk_app_actor_tokens_actor_id_app_actors"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["app_users.id"],
            name=op.f("fk_app_actor_tokens_created_by_app_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["app_workspaces.id"],
            name=op.f("fk_app_actor_tokens_workspace_id_app_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_app_actor_tokens")),
        sa.UniqueConstraint("token_hash", name=op.f("uq_app_actor_tokens_token_hash")),
    )
    op.create_index(
        op.f("ix_app_actor_tokens_actor_id"), "app_actor_tokens", ["actor_id"], unique=False
    )
    op.create_index(
        op.f("ix_app_actor_tokens_workspace_id"), "app_actor_tokens", ["workspace_id"], unique=False
    )
    op.add_column("core_audit_events", sa.Column("agent_actor_id", sa.Uuid(), nullable=True))
    op.add_column("core_audit_events", sa.Column("via", sa.String(length=10), nullable=True))
    op.create_foreign_key(
        op.f("fk_core_audit_events_agent_actor_id_app_actors"),
        "core_audit_events",
        "app_actors",
        ["agent_actor_id"],
        ["id"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    op.drop_constraint(
        op.f("fk_core_audit_events_agent_actor_id_app_actors"),
        "core_audit_events",
        type_="foreignkey",
    )
    op.drop_column("core_audit_events", "via")
    op.drop_column("core_audit_events", "agent_actor_id")
    op.drop_index(op.f("ix_app_actor_tokens_workspace_id"), table_name="app_actor_tokens")
    op.drop_index(op.f("ix_app_actor_tokens_actor_id"), table_name="app_actor_tokens")
    op.drop_table("app_actor_tokens")
    op.drop_index(op.f("ix_app_actors_workspace_id"), table_name="app_actors")
    op.drop_table("app_actors")
