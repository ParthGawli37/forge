"""CI gate for FORGE's native understanding (MVP-001): accuracy on held-out sentences.

The eval sentences are never used for training; a test below enforces that.
"""

from pathlib import Path

from forge_app.assistant.engine import build_engine
from forge_app.assistant.evaluation import evaluate, load
from forge_core.engine.text import normalise

EVAL_SET = Path(__file__).parents[1] / "eval" / "intents.jsonl"
THRESHOLD = 0.90


def test_intent_accuracy_meets_the_gate() -> None:
    report = evaluate(build_engine(), load(EVAL_SET))
    print(report.summary())  # visible with pytest -s, and in CI logs on failure
    assert report.accuracy >= THRESHOLD, report.summary()


def test_eval_sentences_are_not_training_sentences() -> None:
    engine = build_engine()
    training = {normalise(t) for s in engine.skills for t in s.training}
    leaked = [text for text, _ in load(EVAL_SET) if normalise(text) in training]
    assert leaked == []


def test_eval_set_covers_every_intent() -> None:
    engine = build_engine()
    labelled = {intent for _, intent in load(EVAL_SET)}
    assert {s.intent for s in engine.skills} <= labelled
