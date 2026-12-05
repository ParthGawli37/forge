"""Risk-based testing: risk = likelihood x impact, each rated 1 to 5."""

from dataclasses import dataclass

from testforge.techniques.boundaries import TechniqueError

SCALE = range(1, 6)


@dataclass(frozen=True, slots=True)
class Risk:
    likelihood: int
    impact: int
    score: int
    level: str  # low | medium | high
    advice: str


ADVICE = {
    "high": "Test deeply and early: several techniques, automation, and exploratory sessions.",
    "medium": "Cover the main paths and the key negative cases.",
    "low": "Smoke checks are enough.",
}


def score_risk(likelihood: int, impact: int) -> Risk:
    if likelihood not in SCALE or impact not in SCALE:
        raise TechniqueError("Likelihood and impact are each rated from 1 to 5.")
    score = likelihood * impact
    level = "high" if score >= 15 else "medium" if score >= 6 else "low"
    return Risk(likelihood, impact, score, level, ADVICE[level])
