"""autonomy levels and tool effects

ADR 0033. Steps record their tool's ``effect`` (read, write_reversible, write_final,
external) and runs their ``autonomy`` (assist, supervised, autonomous); workspaces get an
Owner-set ``max_autonomy`` cap. Existing steps are backfilled from ``writes`` (every write
tool so far makes drafts, so ``write_reversible``), and existing runs become ``assist``, which
keeps the one-approval-per-write behaviour they were started under.

Revision ID: 55df0654061b
Revises: 3e5467156bce
Create Date: 2026-12-07 13:08:35.749601+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "55df0654061b"
down_revision: str | Sequence[str] | None = "3e5467156bce"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

LEVELS = "'assist', 'supervised', 'autonomous'"
EFFECTS = "'read', 'write_reversible', 'write_final', 'external'"


def upgrade() -> None:
    op.add_column(
        "app_workspaces",
        sa.Column(
            "max_autonomy", sa.String(length=12), server_default="supervised", nullable=False
        ),
    )
    op.add_column(
        "core_agent_runs",
        sa.Column("autonomy", sa.String(length=12), server_default="supervised", nullable=False),
    )
    op.execute("UPDATE core_agent_runs SET autonomy = 'assist'")
    op.add_column("core_agent_steps", sa.Column("effect", sa.String(length=20), nullable=True))
    op.execute(
        "UPDATE core_agent_steps"
        " SET effect = CASE WHEN writes THEN 'write_reversible' ELSE 'read' END"
    )
    op.alter_column("core_agent_steps", "effect", nullable=False)
    op.create_check_constraint(
        op.f("ck_app_workspaces_max_autonomy"), "app_workspaces", f"max_autonomy IN ({LEVELS})"
    )
    op.create_check_constraint(
        op.f("ck_core_agent_runs_autonomy"), "core_agent_runs", f"autonomy IN ({LEVELS})"
    )
    op.create_check_constraint(
        op.f("ck_core_agent_steps_effect"), "core_agent_steps", f"effect IN ({EFFECTS})"
    )


def downgrade() -> None:
    op.drop_constraint(op.f("ck_core_agent_steps_effect"), "core_agent_steps", type_="check")
    op.drop_constraint(op.f("ck_core_agent_runs_autonomy"), "core_agent_runs", type_="check")
    op.drop_constraint(op.f("ck_app_workspaces_max_autonomy"), "app_workspaces", type_="check")
    op.drop_column("core_agent_steps", "effect")
    op.drop_column("core_agent_runs", "autonomy")
    op.drop_column("app_workspaces", "max_autonomy")
