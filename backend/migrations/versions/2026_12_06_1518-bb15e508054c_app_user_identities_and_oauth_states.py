"""app user identities and oauth states

Sign in with Google (ADR 0030): external identities linked to users, pending OpenID Connect
sign-ins, and a nullable password hash for accounts that have no password.
Not workspace-owned (users and sessions are global), so no RLS, like app_users.

Revision ID: bb15e508054c
Revises: 395cc4f4c35e
Create Date: 2026-12-06 15:18:00.032188+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "bb15e508054c"
down_revision: str | Sequence[str] | None = "395cc4f4c35e"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "app_oauth_states",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("state_hash", sa.LargeBinary(length=32), nullable=False),
        sa.Column("provider", sa.String(length=20), nullable=False),
        sa.Column("nonce", sa.String(length=128), nullable=False),
        sa.Column("code_verifier", sa.String(length=128), nullable=False),
        sa.Column("next_path", sa.String(length=512), nullable=False),
        sa.Column("link_user_id", sa.Uuid(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["link_user_id"],
            ["app_users.id"],
            name=op.f("fk_app_oauth_states_link_user_id_app_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_app_oauth_states")),
        sa.UniqueConstraint("state_hash", name=op.f("uq_app_oauth_states_state_hash")),
    )
    op.create_index(
        op.f("ix_app_oauth_states_expires_at"), "app_oauth_states", ["expires_at"], unique=False
    )
    op.create_table(
        "app_user_identities",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("provider", sa.String(length=20), nullable=False),
        sa.Column("subject", sa.String(length=255), nullable=False),
        sa.Column("email", sa.String(length=320), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("last_login_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["app_users.id"],
            name=op.f("fk_app_user_identities_user_id_app_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_app_user_identities")),
        sa.UniqueConstraint(
            "provider", "subject", name=op.f("uq_app_user_identities_provider_subject")
        ),
    )
    op.create_index(
        op.f("ix_app_user_identities_user_id"), "app_user_identities", ["user_id"], unique=False
    )
    op.alter_column(
        "app_users", "password_hash", existing_type=sa.VARCHAR(length=255), nullable=True
    )


def downgrade() -> None:
    # Google-only accounts have no password. "!" is not a valid Argon2 hash, so it can never
    # verify: those accounts stay (with their data) but cannot log in until a password reset.
    op.execute("UPDATE app_users SET password_hash = '!' WHERE password_hash IS NULL")
    op.alter_column(
        "app_users", "password_hash", existing_type=sa.VARCHAR(length=255), nullable=False
    )
    op.drop_index(op.f("ix_app_user_identities_user_id"), table_name="app_user_identities")
    op.drop_table("app_user_identities")
    op.drop_index(op.f("ix_app_oauth_states_expires_at"), table_name="app_oauth_states")
    op.drop_table("app_oauth_states")
