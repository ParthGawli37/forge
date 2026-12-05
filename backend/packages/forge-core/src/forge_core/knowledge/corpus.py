"""Parse knowledge articles: Markdown with a small front matter block, split into chunks.

    ---
    title: Boundary value analysis
    tags: test-design,black-box
    aliases: bva,boundary values
    ---
    Intro paragraph...
    ## How to apply it
    ...

Each ``## `` heading starts a chunk; the text before the first heading is chunk 0, headed by
the title. Chunks are what search ranks and what answers quote.
"""

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path

SLUG = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
MAX_SLUG = 120
_FRONT_MATTER = re.compile(r"\A---\n(?P<meta>.*?)\n---\n(?P<body>.*)\Z", re.DOTALL)


class CorpusError(ValueError):
    """An article is malformed. Raised at load time, so a bad article never ships silently."""


@dataclass(frozen=True, slots=True)
class Chunk:
    ordinal: int
    heading: str
    content: str


@dataclass(frozen=True, slots=True)
class Article:
    slug: str
    title: str
    tags: tuple[str, ...]
    aliases: tuple[str, ...]
    body: str
    chunks: tuple[Chunk, ...]

    @property
    def content_hash(self) -> str:
        """Changes whenever anything stored changes, so sync can skip unchanged articles."""
        raw = "\x1f".join([self.title, ",".join(self.tags), ",".join(self.aliases), self.body])
        return hashlib.sha256(raw.encode()).hexdigest()


def _split_list(value: str) -> tuple[str, ...]:
    return tuple(dict.fromkeys(v.strip().lower() for v in value.split(",") if v.strip()))


def parse_article(slug: str, text: str) -> Article:
    if len(slug) > MAX_SLUG or not SLUG.match(slug):
        raise CorpusError(f"{slug!r}: slugs are lowercase words joined by hyphens")
    match = _FRONT_MATTER.match(text.replace("\r\n", "\n"))
    if not match:
        raise CorpusError(f"{slug}: missing front matter")
    meta: dict[str, str] = {}
    for line in match["meta"].splitlines():
        key, sep, value = line.partition(":")
        if not sep:
            raise CorpusError(f"{slug}: bad front matter line {line!r}")
        meta[key.strip()] = value.strip()
    title = meta.get("title", "")
    if not title:
        raise CorpusError(f"{slug}: a title is required")
    body = match["body"].strip()
    chunks = _chunk(title, body)
    if not chunks:
        raise CorpusError(f"{slug}: the article is empty")
    return Article(
        slug=slug,
        title=title,
        tags=_split_list(meta.get("tags", "")),
        aliases=_split_list(meta.get("aliases", "")),
        body=body,
        chunks=chunks,
    )


def _chunk(title: str, body: str) -> tuple[Chunk, ...]:
    chunks: list[Chunk] = []
    heading = title
    lines: list[str] = []

    def flush() -> None:
        content = "\n".join(lines).strip()
        if content:
            chunks.append(Chunk(len(chunks), heading, content))

    for line in body.splitlines():
        if line.startswith("## "):
            flush()
            heading, lines = line[3:].strip(), []
        else:
            lines.append(line)
    flush()
    return tuple(chunks)


def load_directory(directory: Path) -> list[Article]:
    """Every ``*.md`` file in ``directory``, sorted by slug. Duplicate aliases are an error:
    an alias must point at exactly one article."""
    articles = [
        parse_article(path.stem, path.read_text(encoding="utf-8"))
        for path in sorted(directory.glob("*.md"))
    ]
    owner: dict[str, str] = {}
    for article in articles:
        for alias in article.aliases:
            if alias in owner:
                raise CorpusError(f"alias {alias!r} is used by {owner[alias]} and {article.slug}")
            owner[alias] = article.slug
    return articles
