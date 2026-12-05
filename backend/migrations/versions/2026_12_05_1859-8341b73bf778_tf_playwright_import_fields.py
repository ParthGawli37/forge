"""tf playwright import fields

Imported runs and results keep where they came from (tool version, build, file hash for
idempotency, file:line, browser, retries, failure signature, attachment paths).

Revision ID: 8341b73bf778
Revises: b160246e28a2
Create Date: 2026-12-05 18:59:46.727481+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "8341b73bf778"
down_revision: str | Sequence[str] | None = "b160246e28a2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("tf_test_results", sa.Column("external_id", sa.String(length=200), nullable=True))
    op.add_column(
        "tf_test_results",
        sa.Column("location", sa.String(length=300), server_default="", nullable=False),
    )
    op.add_column(
        "tf_test_results",
        sa.Column("browser", sa.String(length=100), server_default="", nullable=False),
    )
    op.add_column("tf_test_results", sa.Column("duration_ms", sa.Integer(), nullable=True))
    op.add_column(
        "tf_test_results", sa.Column("retries", sa.Integer(), server_default="0", nullable=False)
    )
    op.add_column(
        "tf_test_results", sa.Column("flaky", sa.Boolean(), server_default="false", nullable=False)
    )
    op.add_column("tf_test_results", sa.Column("signature", sa.String(length=16), nullable=True))
    op.add_column(
        "tf_test_results",
        sa.Column(
            "attachments",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default="[]",
            nullable=False,
        ),
    )
    op.add_column(
        "tf_test_runs",
        sa.Column("source", sa.String(length=20), server_default="manual", nullable=False),
    )
    op.add_column(
        "tf_test_runs",
        sa.Column("tool_version", sa.String(length=40), server_default="", nullable=False),
    )
    op.add_column(
        "tf_test_runs",
        sa.Column("build_label", sa.String(length=100), server_default="", nullable=False),
    )
    op.add_column(
        "tf_test_runs", sa.Column("started_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column("tf_test_runs", sa.Column("duration_ms", sa.Integer(), nullable=True))
    op.add_column(
        "tf_test_runs", sa.Column("flaky", sa.Integer(), server_default="0", nullable=False)
    )
    op.add_column("tf_test_runs", sa.Column("file_sha256", sa.String(length=64), nullable=True))
    op.create_unique_constraint(
        op.f("uq_tf_test_runs_project_id_file_sha256"),
        "tf_test_runs",
        ["project_id", "file_sha256"],
    )
    op.create_index(
        "ix_tf_defects_signature", "tf_defects", ["workspace_id", "project_id", "signature"]
    )


def downgrade() -> None:
    op.drop_index("ix_tf_defects_signature", table_name="tf_defects")
    op.drop_constraint(
        op.f("uq_tf_test_runs_project_id_file_sha256"), "tf_test_runs", type_="unique"
    )
    op.drop_column("tf_test_runs", "file_sha256")
    op.drop_column("tf_test_runs", "flaky")
    op.drop_column("tf_test_runs", "duration_ms")
    op.drop_column("tf_test_runs", "started_at")
    op.drop_column("tf_test_runs", "build_label")
    op.drop_column("tf_test_runs", "tool_version")
    op.drop_column("tf_test_runs", "source")
    op.drop_column("tf_test_results", "attachments")
    op.drop_column("tf_test_results", "signature")
    op.drop_column("tf_test_results", "flaky")
    op.drop_column("tf_test_results", "retries")
    op.drop_column("tf_test_results", "duration_ms")
    op.drop_column("tf_test_results", "browser")
    op.drop_column("tf_test_results", "location")
    op.drop_column("tf_test_results", "external_id")
