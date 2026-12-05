"""Tokenisation for classification: words, light stemming, stop words, bigrams."""

import itertools
import re

_WORD = re.compile(r"\{[a-z_]+\}|[a-z0-9]+(?:'[a-z]+)?")
# Kept small on purpose: words like "how", "many", "what", "my" carry intent here.
STOP_WORDS = frozenset(
    {
        "a",
        "an",
        "the",
        "please",
        "can",
        "could",
        "would",
        "you",
        "me",
        "i",
        "to",
        "of",
        "is",
        "are",
        "do",
        "for",
    }
)
_SUFFIXES = ("ing", "ies", "ches", "shes", "xes", "s", "ed")


def stem(word: str) -> str:
    """A tiny suffix stripper: enough to fold plurals and -ing forms, never below 3 letters."""
    if word.startswith("{"):
        return word
    for suffix in _SUFFIXES:
        if word.endswith(suffix) and len(word) - len(suffix) >= 3:
            keep = {"ies": "y", "ches": "ch", "shes": "sh", "xes": "x"}.get(suffix, "")
            return word[: -len(suffix)] + keep
    return word


# Concept lexicon: words that mean the same thing for intent purposes share a concept token,
# so "erase", "wipe" and "delete" all add "#delete". The words themselves are kept as well.
CONCEPTS: dict[str, frozenset[str]] = {
    "#delete": frozenset({"delete", "erase", "wipe", "remove", "clear", "forget", "drop"}),
    "#show": frozenset({"show", "list", "display", "give", "see", "view", "which"}),
    "#count": frozenset({"many", "count", "number", "total", "how many"}),
    "#summary": frozenset(
        {
            "summary",
            "summarise",
            "summarize",
            "overview",
            "status",
            "state",
            "going",
            "doing",
            "describe",
            "about",
            "progress",
            "health",
        }
    ),
    "#greet": frozenset(
        {
            "hello",
            "hi",
            "hey",
            "hiya",
            "morning",
            "afternoon",
            "evening",
            "greetings",
            "yo",
            "howdy",
        }
    ),
    "#thanks": frozenset(
        {"thanks", "thank", "ty", "thx", "cheers", "appreciate", "appreciated", "grateful"}
    ),
    "#help": frozenset(
        {
            "help",
            "capabilities",
            "features",
            "support",
            "examples",
            "stuck",
            "commands",
            "abilities",
            "able",
            "questions",
        }
    ),
    "#save": frozenset({"remember", "note", "save", "keep", "store", "memorise", "memorize"}),
    "#recall": frozenset({"remind", "recall", "saved", "told", "know", "remembered"}),
    "#fact": frozenset({"preference", "prefer", "name", "favourite", "favorite", "like"}),
}
_CONCEPT_OF = {w: c for c, words in CONCEPTS.items() for w in words}


def tokens(text: str) -> list[str]:
    """Stemmed unigrams, concept tokens and bigrams of the stop-word-free words."""
    raw = [w for w in _WORD.findall(text.lower()) if w not in STOP_WORDS]
    words = [stem(w) for w in raw]
    concepts = [_CONCEPT_OF[w] for w in raw if w in _CONCEPT_OF]
    return words + concepts + [f"{a}_{b}" for a, b in itertools.pairwise(words)]


def content_words(text: str) -> list[str]:
    """Unigrams only (no bigrams or concepts), for out-of-scope detection."""
    return [stem(w) for w in _WORD.findall(text.lower()) if w not in STOP_WORDS]
