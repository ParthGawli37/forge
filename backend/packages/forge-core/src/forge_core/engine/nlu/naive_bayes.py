"""Multinomial Naive Bayes, written by hand so every number can be inspected and explained.

P(intent | words) is proportional to P(intent) * product of P(word | intent),
with Laplace (add-alpha) smoothing.
Computed in log space and normalised with log-sum-exp, so the posteriors are probabilities
that sum to 1 and can be compared with a confidence threshold.
"""

import math
from collections import Counter, defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from forge_core.engine.nlu.tokens import content_words, tokens


@dataclass(frozen=True, slots=True)
class Scored:
    intent: str
    probability: float


class NaiveBayes:
    def __init__(self, alpha: float = 0.5) -> None:
        self.alpha = alpha
        self._log_prior: dict[str, float] = {}
        self._log_likelihood: dict[str, dict[str, float]] = {}
        self._log_unseen: dict[str, float] = {}
        self.vocabulary: frozenset[str] = frozenset()

    def fit(self, samples: Iterable[tuple[str, str]]) -> "NaiveBayes":
        docs_per_intent: Counter[str] = Counter()
        word_counts: dict[str, Counter[str]] = defaultdict(Counter)
        for text, intent in samples:
            docs_per_intent[intent] += 1
            word_counts[intent].update(tokens(text))
        if not docs_per_intent:
            raise ValueError("No training samples")
        vocabulary = frozenset(w for counts in word_counts.values() for w in counts)
        total_docs = sum(docs_per_intent.values())
        v = len(vocabulary)
        for intent, n_docs in docs_per_intent.items():
            counts = word_counts[intent]
            denom = sum(counts.values()) + self.alpha * v
            self._log_prior[intent] = math.log(n_docs / total_docs)
            self._log_likelihood[intent] = {
                w: math.log((c + self.alpha) / denom) for w, c in counts.items()
            }
            self._log_unseen[intent] = math.log(self.alpha / denom)
        self.vocabulary = vocabulary
        return self

    def rank(self, text: str) -> list[Scored]:
        """All intents, most probable first. Words never seen in training are ignored."""
        words = [w for w in tokens(text) if w in self.vocabulary]
        scores = {
            intent: prior
            + sum(self._log_likelihood[intent].get(w, self._log_unseen[intent]) for w in words)
            for intent, prior in self._log_prior.items()
        }
        top = max(scores.values())
        log_z = top + math.log(sum(math.exp(s - top) for s in scores.values()))
        ranked = [Scored(i, math.exp(s - log_z)) for i, s in scores.items()]
        return sorted(ranked, key=lambda s: (-s.probability, s.intent))

    def known_words(self, text: str) -> Sequence[str]:
        return [w for w in tokens(text) if w in self.vocabulary]

    def coverage(self, text: str) -> float:
        """Share of the message's words seen in training: low means out of scope."""
        words = [w for w in content_words(text) if not w.startswith("{")]
        if not words:
            return 1.0
        return sum(w in self.vocabulary for w in words) / len(words)
