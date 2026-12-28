"""phone backups: when WhatsApp's nightly backup was last read

Revision ID: cad9442827f1
Revises: 641a0b16ddc8
Create Date: 2026-12-28 17:36:38.335715+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "cad9442827f1"
down_revision: str | Sequence[str] | None = "641a0b16ddc8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("core_phones", sa.Column("backup_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column(
        "core_phones",
        sa.Column("backup_note", sa.String(length=300), server_default="", nullable=False),
    )


def downgrade() -> None:
    op.drop_column("core_phones", "backup_note")
    op.drop_column("core_phones", "backup_at")
