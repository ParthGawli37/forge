"""tf learning attempts

Graded Learning Lab attempts per user (answers, score, criteria). Workspace-owned, with RLS.

Revision ID: 395cc4f4c35e
Revises: 8341b73bf778
Create Date: 2026-12-05 19:17:03.824043+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from forge_core.db import disable_workspace_rls_sql, enable_workspace_rls_sql

revision: str = "395cc4f4c35e"
down_revision: str | Sequence[str] | None = "8341b73bf778"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "tf_learning_attempts",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("mission_id", sa.String(length=60), nullable=False),
        sa.Column("answers", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("score", sa.Integer(), nullable=False),
        sa.Column("passed", sa.Boolean(), nullable=False),
        sa.Column("criteria", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "score BETWEEN 0 AND 100", name=op.f("ck_tf_learning_attempts_score_range")
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["app_users.id"],
            name=op.f("fk_tf_learning_attempts_user_id_app_users"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["app_workspaces.id"],
            name=op.f("fk_tf_learning_attempts_workspace_id_app_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_tf_learning_attempts")),
    )
    op.create_index(
        "ix_tf_learning_attempts_user",
        "tf_learning_attempts",
        ["workspace_id", "user_id", "mission_id"],
        unique=False,
    )
    for statement in enable_workspace_rls_sql("tf_learning_attempts"):
        op.execute(statement)


def downgrade() -> None:
    for statement in disable_workspace_rls_sql("tf_learning_attempts"):
        op.execute(statement)
    op.drop_index("ix_tf_learning_attempts_user", table_name="tf_learning_attempts")
    op.drop_table("tf_learning_attempts")
