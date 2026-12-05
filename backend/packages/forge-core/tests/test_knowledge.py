"""Knowledge base without a database: parsing, chunking, query preparation, and the skill."""

import uuid
from pathlib import Path

import pytest

from forge_core.conversation.state import DialogueState
from forge_core.engine import Engine, TurnContext, TurnEnv
from forge_core.engine.core_skills import core_skills
from forge_core.knowledge import SERVICE, KnowledgeHit, load_directory, parse_article
from forge_core.knowledge.corpus import CorpusError
from forge_core.knowledge.query import contains_phrase, search_terms
from forge_core.knowledge.skill import AskKnowledge, trim

ARTICLE = """---
title: Boundary value analysis
tags: test-design, Black-Box
aliases: bva, boundary values
---
BVA targets the edges of ranges.

## How to apply it
Test min-1, min, max and max+1.

## Tips
Combine with partitions.
"""


def test_parse_article_reads_front_matter_and_splits_chunks_at_headings() -> None:
    article = parse_article("boundary-value-analysis", ARTICLE)
    assert article.title == "Boundary value analysis"
    assert article.tags == ("test-design", "black-box")
    assert article.aliases == ("bva", "boundary values")
    assert [(c.ordinal, c.heading) for c in article.chunks] == [
        (0, "Boundary value analysis"),
        (1, "How to apply it"),
        (2, "Tips"),
    ]
    assert article.chunks[1].content == "Test min-1, min, max and max+1."


def test_content_hash_changes_with_any_stored_field() -> None:
    base = parse_article("bva", ARTICLE)
    assert parse_article("bva", ARTICLE).content_hash == base.content_hash
    assert parse_article("bva", ARTICLE.replace("Tips", "Hints")).content_hash != base.content_hash
    assert parse_article("bva", ARTICLE.replace("bva,", "b,")).content_hash != base.content_hash


@pytest.mark.parametrize(
    ("slug", "text", "message"),
    [
        ("Bad Slug", ARTICLE, "slugs are lowercase"),
        ("no-front-matter", "# Title\nbody", "missing front matter"),
        ("no-title", "---\ntags: a\n---\nbody", "title is required"),
        ("empty", "---\ntitle: Empty\n---\n\n", "empty"),
        ("bad-line", "---\ntitle: X\nnonsense\n---\nbody", "bad front matter"),
    ],
)
def test_malformed_articles_are_rejected(slug: str, text: str, message: str) -> None:
    with pytest.raises(CorpusError, match=message):
        parse_article(slug, text)


def test_an_alias_may_belong_to_only_one_article(tmp_path: Path) -> None:
    (tmp_path / "one.md").write_text("---\ntitle: One\naliases: shared\n---\nx")
    (tmp_path / "two.md").write_text("---\ntitle: Two\naliases: shared\n---\ny")
    with pytest.raises(CorpusError, match="shared"):
        load_directory(tmp_path)


@pytest.mark.parametrize(
    ("question", "terms"),
    [
        ("What is boundary value analysis?", "boundary value analysis"),
        ("Can you explain the difference between smoke and sanity testing", "smoke sanity testing"),
        ("tell me more about pairwise testing", "pairwise testing"),
        ("how do I write a bug report", "write bug report"),
        ("explain", ""),
    ],
)
def test_search_terms_strip_question_phrasing(question: str, terms: str) -> None:
    assert search_terms(question) == terms


def test_contains_phrase_matches_whole_words_only() -> None:
    assert contains_phrase("what is EP?", "ep")
    assert not contains_phrase("next step", "ep")
    assert contains_phrase("is black-box testing useful", "black-box")


def test_trim_keeps_whole_paragraphs() -> None:
    text = "First paragraph.\n\n" + "x" * 50 + "\n\nThird."
    assert trim(text, limit=30) == "First paragraph.\n\n..."
    assert trim("y" * 100, limit=10) == "y" * 100  # never empty


class FakeSearcher:
    def __init__(self, hits: list[KnowledgeHit]) -> None:
        self.hits = hits
        self.questions: list[str] = []

    async def search(self, question: str, limit: int = 5) -> list[KnowledgeHit]:
        self.questions.append(question)
        return self.hits[:limit]


def _hit(slug: str, title: str, heading: str, match: str = "all") -> KnowledgeHit:
    return KnowledgeHit(slug, title, heading, "Test the [[edges]].", "", 1.0, match)


async def _ask(text: str, searcher: FakeSearcher, state: DialogueState | None = None) -> str:
    skill = AskKnowledge(vocabulary={"topic": ["boundary value analysis", "bva"]})
    engine = Engine([*core_skills(), skill])
    ctx = TurnContext(
        uuid.uuid4(),
        uuid.uuid4(),
        "Ada",
        {},
        state or DialogueState(),
        engine.skills,
        TurnEnv(services={SERVICE: searcher}),
    )
    result = await engine.respond(text, ctx)
    assert result.understanding.intent == "ask_knowledge", result.trace
    return result.text


@pytest.mark.anyio
async def test_skill_quotes_the_best_section_and_cites_it() -> None:
    searcher = FakeSearcher(
        [
            _hit("bva", "Boundary value analysis", "How to apply it"),
            _hit("ep", "Equivalence partitioning", "Equivalence partitioning"),
        ]
    )
    text = await _ask("what is bva", searcher)
    assert searcher.questions == ["what is bva"]  # the skill searches with the user's words
    assert text.startswith("Boundary value analysis: How to apply it\n\nTest the edges.")
    assert 'Source: "Boundary value analysis", section "How to apply it"' in text
    assert "Related: Equivalence partitioning" in text


@pytest.mark.anyio
async def test_skill_says_when_a_match_is_only_close() -> None:
    text = await _ask("explain bva", FakeSearcher([_hit("bva", "BVA", "BVA", match="any")]))
    assert text.startswith("I didn't find an exact match")


@pytest.mark.anyio
async def test_skill_admits_when_nothing_matches() -> None:
    text = await _ask("what is bva", FakeSearcher([]))
    assert text.startswith("I couldn't find that in the Knowledge base")
    assert "won't guess" in text


@pytest.mark.anyio
async def test_a_pronoun_refers_to_the_topic_in_focus() -> None:
    searcher = FakeSearcher([_hit("bva", "Boundary value analysis", "Example")])
    state = DialogueState().with_focus(
        {"topic": {"value": "Boundary value analysis", "slug": "bva"}}
    )
    await _ask("explain it with an example", searcher, state)
    assert searcher.questions == ["Boundary value analysis explain it with an example"]
