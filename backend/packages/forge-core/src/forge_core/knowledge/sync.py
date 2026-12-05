"""Load a pack's articles into the knowledge tables. Idempotent: unchanged articles (same
content hash) are skipped, changed ones are rewritten, removed ones are deleted.

Runs at application startup. A transaction-level advisory lock serialises concurrent workers,
so two processes starting together cannot interleave their writes.
"""

from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from forge_core.knowledge.corpus import Article
from forge_core.knowledge.models import KbArticle, KbChunk

# Arbitrary constant identifying "knowledge sync" among advisory locks.
SYNC_LOCK = 0x4B42_5359


@dataclass(frozen=True, slots=True)
class SyncReport:
    created: int = 0
    updated: int = 0
    deleted: int = 0
    unchanged: int = 0


async def sync_pack(db: AsyncSession, pack: str, articles: Sequence[Article]) -> SyncReport:
    """Make the stored articles of ``pack`` equal ``articles``. Commits."""
    await db.execute(select(func.pg_advisory_xact_lock(SYNC_LOCK)))
    existing = {
        a.slug: a for a in await db.scalars(select(KbArticle).where(KbArticle.pack == pack))
    }
    created = updated = unchanged = 0
    for article in articles:
        row = existing.pop(article.slug, None)
        if row is not None and row.content_hash == article.content_hash:
            unchanged += 1
            continue
        if row is None:
            row = KbArticle(slug=article.slug, pack=pack)
            db.add(row)
            created += 1
        else:
            await db.execute(delete(KbChunk).where(KbChunk.article_id == row.id))
            updated += 1
        row.title = article.title
        row.tags = list(article.tags)
        row.aliases = list(article.aliases)
        row.body = article.body
        row.content_hash = article.content_hash
        await db.flush()
        keywords = " ".join([article.title, *article.tags, *article.aliases]).replace("-", " ")
        db.add_all(
            KbChunk(
                article_id=row.id,
                ordinal=c.ordinal,
                heading=c.heading,
                content=c.content,
                keywords=keywords,
            )
            for c in article.chunks
        )
    for row in existing.values():
        await db.delete(row)
    await db.commit()
    return SyncReport(created, updated, len(existing), unchanged)
