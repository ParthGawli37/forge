"""Search the knowledge base: alias lookup first, then Postgres full-text search.

1. Alias: if the question names an article's alias ("bva", "smoke testing"), that article
   ranks first. Longest alias wins, so "sanity testing" beats "testing".
2. Full text: every topic word must match (AND). If nothing matches, any word may match (OR),
   and the result is marked inexact so callers can say "closest match".

Ranking uses ``ts_rank_cd`` over weighted vectors (title and aliases > headings > body).
"""

import re
from dataclasses import dataclass
from typing import Protocol, runtime_checkable

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from forge_core.knowledge.models import KbArticle, KbChunk
from forge_core.knowledge.query import contains_phrase, search_terms

SERVICE = "knowledge"
MAX_RESULTS = 10
# Markers around matched words in snippets. Plain text, so clients can render them safely.
HIGHLIGHT_START = "[["
HIGHLIGHT_END = "]]"
ALIAS_RANK = 10.0


@dataclass(frozen=True, slots=True)
class KnowledgeHit:
    slug: str
    title: str
    heading: str
    content: str  # the whole matching chunk, Markdown
    snippet: str  # a short excerpt with [[highlights]]
    rank: float
    match: str  # alias | all | any


@dataclass(frozen=True, slots=True)
class ArticleSummary:
    slug: str
    title: str
    tags: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class ArticleFull:
    slug: str
    title: str
    tags: tuple[str, ...]
    body: str


@runtime_checkable
class KnowledgeSearcher(Protocol):
    async def search(self, question: str, limit: int = 5) -> list[KnowledgeHit]: ...


# For OR queries: the query's lexemes that appear in at most COMMON_SHARE of chunks. Words
# like "test" occur everywhere, and alone they would make every article a "match".
COMMON_SHARE = 0.2
_RARE_LEXEMES = text(
    """
    WITH lex AS (SELECT DISTINCT unnest(tsvector_to_array(to_tsvector('english', :terms))) AS w),
    total AS (SELECT count(*) AS n FROM core_kb_chunks)
    SELECT lex.w FROM lex, total
    WHERE (SELECT count(*) FROM core_kb_chunks c WHERE c.search @@ quote_literal(lex.w)::tsquery)
          <= CAST(:share AS float8) * total.n
    ORDER BY lex.w
    """
)

_FTS = text(
    """
    WITH q AS (
        SELECT CASE WHEN :mode = 'all' THEN plainto_tsquery('english', :terms)
               ELSE to_tsquery('simple', :terms)
               END AS query
    ),
    best AS (
        SELECT DISTINCT ON (a.id)
            a.slug, a.title, c.heading, c.content, c.ordinal,
            ts_rank_cd(c.search, q.query) AS rank,
            ts_headline('english', c.content, q.query,
                'StartSel=[[, StopSel=]], MaxWords=30, MinWords=12, MaxFragments=1') AS snippet
        FROM core_kb_chunks c
        JOIN core_kb_articles a ON a.id = c.article_id
        CROSS JOIN q
        WHERE c.search @@ q.query
        ORDER BY a.id, rank DESC, c.ordinal
    )
    SELECT slug, title, heading, content, snippet, rank FROM best
    ORDER BY rank DESC, slug
    LIMIT :limit
    """
)


class SqlKnowledgeSearcher:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def search(self, question: str, limit: int = 5) -> list[KnowledgeHit]:
        limit = max(1, min(limit, MAX_RESULTS))
        terms = search_terms(question)
        hits: list[KnowledgeHit] = []
        if terms:
            for mode in ("all", "any"):
                if mode == "any":
                    rare = await self.db.scalars(
                        _RARE_LEXEMES, {"terms": terms, "share": COMMON_SHARE}
                    )
                    # Lexemes are [a-z0-9'-] stems; quote each so to_tsquery reads it literally.
                    terms = " | ".join("'" + w.replace("'", "''") + "'" for w in rare)
                    if not terms:
                        break
                rows = await self.db.execute(_FTS, {"mode": mode, "terms": terms, "limit": limit})
                hits = [
                    KnowledgeHit(r.slug, r.title, r.heading, r.content, r.snippet, r.rank, mode)
                    for r in rows
                ]
                if hits:
                    break
        alias_slug = await self._alias_match(question)
        if alias_slug:
            hits = [
                await self._alias_hit(alias_slug, hits),
                *(h for h in hits if h.slug != alias_slug),
            ]
        return hits[:limit]

    async def _alias_match(self, question: str) -> str | None:
        rows = await self.db.execute(select(KbArticle.slug, KbArticle.aliases))
        best: tuple[int, str] | None = None
        for slug, aliases in rows:
            for alias in aliases:
                if contains_phrase(question, alias) and (best is None or len(alias) > best[0]):
                    best = (len(alias), slug)
        return best[1] if best else None

    async def _alias_hit(self, slug: str, hits: list[KnowledgeHit]) -> KnowledgeHit:
        for hit in hits:
            if hit.slug == slug:
                return KnowledgeHit(
                    hit.slug, hit.title, hit.heading, hit.content, hit.snippet, ALIAS_RANK, "alias"
                )
        row = (
            await self.db.execute(
                select(KbArticle.title, KbChunk.heading, KbChunk.content)
                .join(KbChunk, KbChunk.article_id == KbArticle.id)
                .where(KbArticle.slug == slug)
                .order_by(KbChunk.ordinal)
                .limit(1)
            )
        ).one()
        return KnowledgeHit(
            slug, row.title, row.heading, row.content, _excerpt(row.content), ALIAS_RANK, "alias"
        )

    async def articles(self) -> list[ArticleSummary]:
        rows = await self.db.execute(
            select(KbArticle.slug, KbArticle.title, KbArticle.tags).order_by(KbArticle.title)
        )
        return [ArticleSummary(r.slug, r.title, tuple(r.tags)) for r in rows]

    async def article(self, slug: str) -> ArticleFull | None:
        row = (
            await self.db.execute(
                select(KbArticle.slug, KbArticle.title, KbArticle.tags, KbArticle.body).where(
                    KbArticle.slug == slug
                )
            )
        ).one_or_none()
        return ArticleFull(row.slug, row.title, tuple(row.tags), row.body) if row else None


def _excerpt(content: str, words: int = 30) -> str:
    parts = re.split(r"\s+", content.strip())
    return " ".join(parts[:words]) + (" ..." if len(parts) > words else "")
