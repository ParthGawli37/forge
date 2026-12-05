"""Knowledge tables (prefix ``core_kb_``). Global reference content shared by every workspace:
no ``workspace_id`` and no RLS. Nothing private is ever stored here (see docs/adr/0012)."""

import uuid
from datetime import datetime

from sqlalchemy import (
    Computed,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import ARRAY, TSVECTOR
from sqlalchemy.orm import Mapped, mapped_column

from forge_core.db import Base

# Title, tags and aliases (A) outrank a section heading (B), which outranks body text (C).
SEARCH_VECTOR = (
    "setweight(to_tsvector('english'::regconfig, keywords), 'A') || "
    "setweight(to_tsvector('english'::regconfig, heading), 'B') || "
    "setweight(to_tsvector('english'::regconfig, content), 'C')"
)


class KbArticle(Base):
    __tablename__ = "core_kb_articles"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    slug: Mapped[str] = mapped_column(String(120), unique=True)
    # The pack that supplied the article (e.g. "testforge"); sync only touches its own pack.
    pack: Mapped[str] = mapped_column(String(40), index=True)
    title: Mapped[str] = mapped_column(String(200))
    tags: Mapped[list[str]] = mapped_column(ARRAY(String(60)), default=list)
    aliases: Mapped[list[str]] = mapped_column(ARRAY(String(120)), default=list)
    body: Mapped[str] = mapped_column(Text)
    content_hash: Mapped[str] = mapped_column(String(64))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class KbChunk(Base):
    __tablename__ = "core_kb_chunks"
    __table_args__ = (
        UniqueConstraint("article_id", "ordinal"),
        Index("ix_core_kb_chunks_search", "search", postgresql_using="gin"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    article_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("core_kb_articles.id", ondelete="CASCADE")
    )
    ordinal: Mapped[int]
    heading: Mapped[str] = mapped_column(String(200))
    content: Mapped[str] = mapped_column(Text)
    # Copied from the article so the generated column can weight them (a generated column
    # cannot read another table).
    keywords: Mapped[str] = mapped_column(Text)
    search: Mapped[str] = mapped_column(TSVECTOR, Computed(SEARCH_VECTOR, persisted=True))
