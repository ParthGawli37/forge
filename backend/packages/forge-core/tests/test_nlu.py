"""Understanding building blocks: tokens, Naive Bayes, entities, the decision policy."""

import math
import uuid

import pytest

from forge_core.conversation.state import DialogueState
from forge_core.engine import Engine, TurnContext, TurnEnv
from forge_core.engine.core_skills import core_skills
from forge_core.engine.nlu.entities import delexicalise, extract
from forge_core.engine.nlu.naive_bayes import NaiveBayes
from forge_core.engine.nlu.tokens import stem, tokens

pytestmark = pytest.mark.anyio


def test_tokens_stem_drop_stop_words_add_concepts_and_bigrams() -> None:
    assert stem("projects") == "project" and stem("testing") == "test" and stem("is") == "is"
    out = tokens("Please erase the test cases")
    assert "erase" in out and "#delete" in out and "test_case" in out and "the" not in out


def test_naive_bayes_posteriors_sum_to_one_and_rank_sensibly() -> None:
    nb = NaiveBayes().fit(
        [("count the cases", "count"), ("how many cases", "count"), ("show the cases", "list")]
    )
    ranked = nb.rank("how many")
    assert ranked[0].intent == "count"
    assert math.isclose(sum(s.probability for s in ranked), 1.0)
    assert nb.coverage("how many bananas") == pytest.approx(2 / 3)


def test_naive_bayes_needs_samples() -> None:
    with pytest.raises(ValueError):
        NaiveBayes().fit([])


def test_entities_prefer_the_longest_vocabulary_term_and_never_overlap() -> None:
    text = 'how many draft cases in Checkout v2 between 1 and 10 called "Pay now"'
    found = extract(text, {"project": ["Checkout", "Checkout v2"], "status": ["draft"]})
    assert [(e.type, e.value) for e in found] == [
        ("status", "draft"),
        ("project", "Checkout v2"),
        ("range", "1..10"),
        ("quoted", "Pay now"),
    ]
    expected = "how many {status} cases in {project} {range} called {quoted}"
    assert delexicalise(text, found) == expected


def _ctx(engine: Engine, state: DialogueState | None = None) -> TurnContext:
    return TurnContext(
        uuid.uuid4(), uuid.uuid4(), "Ada", {}, state or DialogueState(), engine.skills, TurnEnv()
    )


async def test_ambiguous_message_gets_a_clarifying_question_and_the_answer_is_used() -> None:
    engine = Engine(core_skills())
    understanding = engine.understand("my name")
    assert understanding.method in {"clarify", "naive_bayes", "fallback"}

    # Force an ambiguous case through the public path: a message whose top two are close.
    ambiguous = next(
        text
        for text in ["what my name", "name please", "my preference", "remember forget"]
        if engine.understand(text).method == "clarify"
    )
    asked = await engine.respond(ambiguous, _ctx(engine))
    assert asked.text.startswith("I'm not sure what you meant.")
    assert asked.state.active_intent == "_clarify"

    chosen = await engine.respond("2", _ctx(engine, asked.state))
    second = asked.understanding.alternatives[1][0]
    assert chosen.understanding.intent == second
    assert chosen.state.active_intent in {None, second}


async def test_out_of_scope_message_falls_back() -> None:
    engine = Engine(core_skills())
    u = engine.understand("book a table at an italian restaurant")
    assert u.intent == "unknown" and "words known" in u.evidence
