"""drop model provider connections and usage

FORGE no longer calls AI models, so the saved provider connections (with their encrypted keys)
and the per-call usage log are removed. Downgrading recreates the empty tables, not the data.

Revision ID: 7c1f0a92de34
Revises: dcc094b70a5f
Create Date: 2026-12-27 17:00:00+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from forge_core.db import disable_workspace_rls_sql, enable_workspace_rls_sql

revision: str = "7c1f0a92de34"
down_revision: str | Sequence[str] | None = "dcc094b70a5f"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

RLS_TABLES = ("core_provider_connections", "core_model_usage")


def upgrade() -> None:
    for table in RLS_TABLES:
        for statement in disable_workspace_rls_sql(table):
            op.execute(statement)
    op.drop_index("ix_core_model_usage_time", table_name="core_model_usage")
    op.drop_table("core_model_usage")
    op.drop_index(
        "uq_core_provider_connections_default",
        table_name="core_provider_connections",
        postgresql_where=sa.text("is_default"),
    )
    op.drop_table("core_provider_connections")


def downgrade() -> None:
    op.create_table(
        "core_provider_connections",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("kind", sa.String(length=30), nullable=False),
        sa.Column("label", sa.String(length=80), nullable=False),
        sa.Column("base_url", sa.String(length=500), nullable=False),
        sa.Column("model", sa.String(length=200), nullable=False),
        sa.Column("encrypted_key", sa.Text(), nullable=True),
        sa.Column("key_hint", sa.String(length=10), server_default="", nullable=False),
        sa.Column("enabled", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("is_default", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("last_status", sa.String(length=20), nullable=True),
        sa.Column("last_error", sa.String(length=300), nullable=True),
        sa.Column("last_checked_at", sa.DateTime(timezone=True), nullable=True),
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
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["app_users.id"],
            name=op.f("fk_core_provider_connections_created_by_app_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["app_workspaces.id"],
            name=op.f("fk_core_provider_connections_workspace_id_app_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_core_provider_connections")),
        sa.UniqueConstraint(
            "workspace_id", "id", name=op.f("uq_core_provider_connections_workspace_id_id")
        ),
        sa.UniqueConstraint(
            "workspace_id", "label", name=op.f("uq_core_provider_connections_workspace_id_label")
        ),
    )
    op.create_index(
        "uq_core_provider_connections_default",
        "core_provider_connections",
        ["workspace_id"],
        unique=True,
        postgresql_where=sa.text("is_default"),
    )
    op.create_table(
        "core_model_usage",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("seq", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("connection_id", sa.Uuid(), nullable=True),
        sa.Column("user_id", sa.Uuid(), nullable=True),
        sa.Column("provider", sa.String(length=30), nullable=False),
        sa.Column("model", sa.String(length=200), nullable=False),
        sa.Column("purpose", sa.String(length=30), nullable=False),
        sa.Column("input_tokens", sa.Integer(), nullable=False),
        sa.Column("output_tokens", sa.Integer(), nullable=False),
        sa.Column("latency_ms", sa.Integer(), nullable=False),
        sa.Column("ok", sa.Boolean(), nullable=False),
        sa.Column("error_kind", sa.String(length=40), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "input_tokens >= 0 AND output_tokens >= 0", name=op.f("ck_core_model_usage_tokens")
        ),
        sa.ForeignKeyConstraint(
            ["connection_id"],
            ["core_provider_connections.id"],
            name=op.f("fk_core_model_usage_connection_id_core_provider_connections"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["app_users.id"],
            name=op.f("fk_core_model_usage_user_id_app_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["app_workspaces.id"],
            name=op.f("fk_core_model_usage_workspace_id_app_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_core_model_usage")),
        sa.UniqueConstraint("seq", name=op.f("uq_core_model_usage_seq")),
    )
    op.create_index(
        "ix_core_model_usage_time", "core_model_usage", ["workspace_id", "created_at"], unique=False
    )
    for table in RLS_TABLES:
        for statement in enable_workspace_rls_sql(table):
            op.execute(statement)
