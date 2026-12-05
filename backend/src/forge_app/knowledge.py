"""The knowledge base over HTTP, and its startup sync.

Articles are global reference content, so these routes need a signed-in user but no
workspace. Search terms travel in the query string, which the access log never records.
"""

import logging
from typing import Annotated

from fastapi import APIRouter, Path, Query
from pydantic import BaseModel
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from forge_app.platform.auth.dependencies import CurrentUser, DbSession
from forge_app.platform.errors import NotFoundError
from forge_core.knowledge.corpus import MAX_SLUG
from forge_core.knowledge.query import MAX_QUERY
from forge_core.knowledge.search import MAX_RESULTS, SqlKnowledgeSearcher
from forge_core.knowledge.sync import sync_pack
from testforge import knowledge

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/knowledge", tags=["knowledge"])


async def sync_knowledge(sessionmaker: async_sessionmaker[AsyncSession]) -> None:
    """Never stops the app from starting: if the database is down, health reports it and the
    next start syncs. Malformed articles are a different matter and fail before this runs."""
    try:
        async with sessionmaker() as db:
            report = await sync_pack(db, knowledge.PACK, knowledge.articles())
    except (OSError, SQLAlchemyError) as exc:
        logger.warning("knowledge sync skipped", extra={"error_type": type(exc).__name__})
        return
    logger.info(
        "knowledge synced",
        extra={
            "kb_pack": knowledge.PACK,
            "kb_created": report.created,
            "kb_updated": report.updated,
            "kb_deleted": report.deleted,
            "kb_unchanged": report.unchanged,
        },
    )


class ArticleSummary(BaseModel):
    slug: str
    title: str
    tags: list[str]


class Article(ArticleSummary):
    body: str


class SearchHit(BaseModel):
    slug: str
    title: str
    heading: str
    snippet: str
    match: str


@router.get("/articles", response_model=list[ArticleSummary])
async def list_articles(_: CurrentUser, db: DbSession) -> list[ArticleSummary]:
    rows = await SqlKnowledgeSearcher(db).articles()
    return [ArticleSummary(slug=a.slug, title=a.title, tags=list(a.tags)) for a in rows]


@router.get("/articles/{slug}", response_model=Article)
async def get_article(
    _: CurrentUser,
    db: DbSession,
    slug: Annotated[str, Path(max_length=MAX_SLUG, pattern=r"^[a-z0-9-]+$")],
) -> Article:
    article = await SqlKnowledgeSearcher(db).article(slug)
    if article is None:
        raise NotFoundError("Article not found")
    return Article(
        slug=article.slug, title=article.title, tags=list(article.tags), body=article.body
    )


@router.get("/search", response_model=list[SearchHit])
async def search(
    _: CurrentUser,
    db: DbSession,
    q: Annotated[str, Query(min_length=1, max_length=MAX_QUERY)],
    limit: Annotated[int, Query(ge=1, le=MAX_RESULTS)] = 5,
) -> list[SearchHit]:
    hits = await SqlKnowledgeSearcher(db).search(q, limit)
    return [
        SearchHit(slug=h.slug, title=h.title, heading=h.heading, snippet=h.snippet, match=h.match)
        for h in hits
    ]
