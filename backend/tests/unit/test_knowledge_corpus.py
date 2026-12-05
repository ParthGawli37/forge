"""The bundled TESTFORGE articles: every one parses, and their topics don't hijack other
skills' entities."""

from forge_app.assistant.evaluation import EVAL_VOCABULARY
from testforge import knowledge
from testforge.assistant.pack import PRIORITIES, STATUSES

MIN_ARTICLES = 30


def test_every_bundled_article_parses_into_sections() -> None:
    articles = knowledge.articles()
    assert len(articles) >= MIN_ARTICLES
    for article in articles:
        assert len(article.chunks) >= 2, f"{article.slug} has no ## sections"
        assert article.tags, f"{article.slug} has no tags"
        assert article.aliases, f"{article.slug} has no aliases"
        assert len(article.body.split()) >= 80, f"{article.slug} is too short to be useful"


def test_topic_terms_do_not_shadow_other_entities() -> None:
    other = {t.lower() for t in (*STATUSES, *PRIORITIES, *EVAL_VOCABULARY["project"])}
    # Generic words would turn "how many test cases" into a knowledge question.
    generic = {"test", "tests", "testing", "test case", "test cases", "bug", "bugs", "priority"}
    assert not (set(knowledge.topic_terms()) & (other | generic))
