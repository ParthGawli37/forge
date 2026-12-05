"""baseline

The empty starting point of the schema. Every later migration builds on this revision.

Revision ID: 7aec8163472f
Revises:
Create Date: 2026-12-05 15:31:02.585159+00:00
"""

from collections.abc import Sequence

revision: str = "7aec8163472f"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
