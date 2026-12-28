"""Deterministic triage help: a severity suggestion with reasons, and likely duplicates.

These are suggestions shown to the tester, never applied automatically. The rules follow the
knowledge base article on severity versus priority: crash, data loss, security or a blocked
main flow is critical; a broken feature is major; cosmetic issues are trivial.
"""

import re
from collections.abc import Iterable
from dataclasses import dataclass

from testforge.models import DefectSeverity

_RULES: tuple[tuple[DefectSeverity, str, tuple[str, ...]], ...] = (
    (DefectSeverity.CRITICAL, "crash or hang",
     ("crash", "crashes", "crashed", "freeze", "freezes", "hangs", "unresponsive")),
    (DefectSeverity.CRITICAL, "data loss or corruption",
     ("data loss", "lost data", "deleted", "corrupt", "corrupted", "wiped")),
    (DefectSeverity.CRITICAL, "security or privacy",
     ("security", "xss", "sql injection", "csrf", "leak", "leaks", "exposed",
      "unauthorized", "unauthorised", "password visible", "another user")),
    (DefectSeverity.CRITICAL, "blocks a main flow with no workaround",
     ("cannot log in", "can't log in", "cannot login", "unable to log in", "cannot pay",
      "can't pay", "payment fails", "checkout fails", "no workaround", "blocks")),
    (DefectSeverity.MAJOR, "a feature is broken",
     ("500", "server error", "exception", "error", "fails", "failed", "broken",
      "does not work", "doesn't work", "not working", "wrong total", "incorrect")),
    (DefectSeverity.TRIVIAL, "cosmetic",
     ("typo", "spelling", "misspelled", "misaligned", "alignment", "colour", "color",
      "font", "padding", "margin", "cosmetic", "pixel")),
)  # fmt: skip
_ORDER = [DefectSeverity.CRITICAL, DefectSeverity.MAJOR, DefectSeverity.TRIVIAL]
_WORD = re.compile(r"[a-z0-9]+")
_STOP_WORDS = (
    "a an and are as at be but by can't cannot does doesn't for from in is it of on or the "
    "to when with not no page button shows show user users"
)
_STOP = frozenset(_STOP_WORDS.split())
DUPLICATE_THRESHOLD = 0.4


@dataclass(frozen=True)
class SeveritySuggestion:
    severity: DefectSeverity
    reasons: tuple[str, ...]


def _contains(text: str, phrase: str) -> bool:
    return re.search(rf"(?<![a-z0-9]){re.escape(phrase)}(?![a-z0-9])", text) is not None


def suggest_severity(*texts: str) -> SeveritySuggestion:
    """Pick the most severe matching rule; minor when nothing matches."""
    text = " ".join(texts).lower()
    hits: dict[DefectSeverity, list[str]] = {}
    for severity, reason, phrases in _RULES:
        found = [p for p in phrases if _contains(text, p)]
        if found:
            hits.setdefault(severity, []).append(f"{reason} ('{found[0]}')")
    for severity in _ORDER:
        if severity in hits:
            return SeveritySuggestion(severity, tuple(hits[severity]))
    return SeveritySuggestion(DefectSeverity.MINOR, ("no strong signal; minor is the default",))


def words(text: str) -> frozenset[str]:
    return frozenset(w for w in _WORD.findall(text.lower()) if w not in _STOP and len(w) > 1)


def similarity(a: str, b: str) -> float:
    """Jaccard overlap of meaningful words (0 to 1)."""
    left, right = words(a), words(b)
    union = left | right
    if not union:
        return 0.0
    return len(left & right) / len(union)


@dataclass(frozen=True)
class Candidate[K]:
    key: K
    score: float


def likely_duplicates[K](
    text: str, existing: Iterable[tuple[K, str]], *, limit: int = 3
) -> list[Candidate[K]]:
    """Existing defects whose text overlaps enough to be worth a look, best first."""
    scored = [Candidate(key, round(similarity(text, other), 3)) for key, other in existing]
    good = [c for c in scored if c.score >= DUPLICATE_THRESHOLD]
    return sorted(good, key=lambda c: -c.score)[:limit]
