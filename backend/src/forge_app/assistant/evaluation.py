"""Intent evaluation: run the composed engine over a labelled set and score it.

Used by the CI gate (tests/unit/test_intent_eval.py) and by ``scripts/eval_intents.py``.
"""

import json
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from forge_core.engine import Engine, TurnEnv
from forge_core.engine.text import clean

EVAL_VOCABULARY = {"project": ["Checkout", "Mobile App", "Payments API"]}


@dataclass
class EvalReport:
    total: int = 0
    correct: int = 0
    per_intent: dict[str, Counter[str]] = field(default_factory=lambda: defaultdict(Counter))
    errors: list[tuple[str, str, str]] = field(default_factory=list)

    @property
    def accuracy(self) -> float:
        return self.correct / self.total if self.total else 0.0

    def summary(self) -> str:
        lines = [f"accuracy {self.accuracy:.1%} ({self.correct}/{self.total})"]
        for intent, counts in sorted(self.per_intent.items()):
            n = sum(counts.values())
            lines.append(f"  {intent:22} {counts[intent]}/{n}")
        lines += [f"  MISS {text!r}: expected {exp}, got {got}" for text, exp, got in self.errors]
        return "\n".join(lines)


def load(path: Path) -> list[tuple[str, str]]:
    rows = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
    return [(r["text"], r["intent"]) for r in rows]


def evaluate(engine: Engine, samples: list[tuple[str, str]]) -> EvalReport:
    env = TurnEnv(vocabularies=EVAL_VOCABULARY)
    report = EvalReport()
    for text, expected in samples:
        got = engine.understand(clean(text), env).intent
        report.total += 1
        report.per_intent[expected][got] += 1
        if got == expected:
            report.correct += 1
        else:
            report.errors.append((text, expected, got))
    return report
