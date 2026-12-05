"""FORGE CORE knowledge base: Markdown articles from product packs, chunked and searched with
Postgres full-text search. Retrieval only: answers quote the articles and cite them."""

from forge_core.knowledge.corpus import Article, Chunk, load_directory, parse_article
from forge_core.knowledge.search import SERVICE, KnowledgeHit, KnowledgeSearcher

__all__ = [
    "SERVICE",
    "Article",
    "Chunk",
    "KnowledgeHit",
    "KnowledgeSearcher",
    "load_directory",
    "parse_article",
]
