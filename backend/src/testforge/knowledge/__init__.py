"""TESTFORGE's knowledge pack: original QA articles in ``articles/`` (Markdown).

FORGE CORE stores and searches them; this package only says where they are.
"""

from functools import cache
from pathlib import Path

from forge_core.knowledge import Article, load_directory

PACK = "testforge"
ARTICLES_DIR = Path(__file__).parent / "articles"


@cache
def articles() -> tuple[Article, ...]:
    """Parsed once per process. A malformed article raises at startup, not at query time."""
    return tuple(load_directory(ARTICLES_DIR))


def topic_terms() -> list[str]:
    """Titles and aliases, so the engine can recognise a QA topic in a message."""
    return sorted({t for a in articles() for t in (a.title.lower(), *a.aliases)})
