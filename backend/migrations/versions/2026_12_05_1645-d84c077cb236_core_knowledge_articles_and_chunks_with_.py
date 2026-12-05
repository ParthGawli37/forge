"""FORGE CORE knowledge articles and chunks with weighted full-text search

Global reference content: no workspace_id and no RLS (docs/adr/0012).

Revision ID: d84c077cb236
Revises: 7b547eeebd17
Create Date: 2026-12-05 16:45:02.932700+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "d84c077cb236"
down_revision: str | Sequence[str] | None = "7b547eeebd17"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "core_kb_articles",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("slug", sa.String(length=120), nullable=False),
        sa.Column("pack", sa.String(length=40), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("tags", postgresql.ARRAY(sa.String(length=60)), nullable=False),
        sa.Column("aliases", postgresql.ARRAY(sa.String(length=120)), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_core_kb_articles")),
        sa.UniqueConstraint("slug", name=op.f("uq_core_kb_articles_slug")),
    )
    op.create_index(op.f("ix_core_kb_articles_pack"), "core_kb_articles", ["pack"], unique=False)
    op.create_table(
        "core_kb_chunks",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("article_id", sa.Uuid(), nullable=False),
        sa.Column("ordinal", sa.Integer(), nullable=False),
        sa.Column("heading", sa.String(length=200), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("keywords", sa.Text(), nullable=False),
        sa.Column(
            "search",
            postgresql.TSVECTOR(),
            sa.Computed(
                "setweight(to_tsvector('english'::regconfig, keywords), 'A') || "
                "setweight(to_tsvector('english'::regconfig, heading), 'B') || "
                "setweight(to_tsvector('english'::regconfig, content), 'C')",
                persisted=True,
            ),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["article_id"],
            ["core_kb_articles.id"],
            name=op.f("fk_core_kb_chunks_article_id_core_kb_articles"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_core_kb_chunks")),
        sa.UniqueConstraint(
            "article_id", "ordinal", name=op.f("uq_core_kb_chunks_article_id_ordinal")
        ),
    )
    op.create_index(
        "ix_core_kb_chunks_search",
        "core_kb_chunks",
        ["search"],
        unique=False,
        postgresql_using="gin",
    )


def downgrade() -> None:
    op.drop_index("ix_core_kb_chunks_search", table_name="core_kb_chunks", postgresql_using="gin")
    op.drop_table("core_kb_chunks")
    op.drop_index(op.f("ix_core_kb_articles_pack"), table_name="core_kb_articles")
    op.drop_table("core_kb_articles")
