"""Turn a question into search terms. Pure functions, unit tested.

Postgres drops English stopwords ("what", "is", "the") itself; this removes the question
phrasing it does not know ("explain", "tell me about", "difference between") so an AND query
is left with only the topic.
"""

import re

MAX_QUERY = 300

_LEAD = re.compile(
    r"^(?:(?:please|hey|ok|so|forge)[ ,]+)*"
    r"(?:(?:can|could|would) you |do you know |i want to know |i'd like to know )?"
    r"(?:what(?:'s| is| are| does| do)?|explain|define|describe|tell me(?: more)? about|"
    r"teach me(?: about)?|help me understand|give me an overview of|how (?:do|should|can|to)|"
    r"why (?:do|should|is|are)|when (?:do|should|to)|what do you know about|meaning of|"
    r"show me)\b",
    re.IGNORECASE,
)
_FILLER = frozenset(
    {
        "a",
        "an",
        "the",
        "difference",
        "differences",
        "between",
        "vs",
        "versus",
        "mean",
        "means",
        "meaning",
        "explain",
        "example",
        "examples",
        "please",
        "simple",
        "simply",
        "basics",
        "basic",
        "overview",
        "concept",
        "idea",
        "work",
        "works",
        "i",
        "we",
        "you",
        "me",
        "my",
        "in",
        "of",
        "for",
        "about",
        "to",
        "and",
        "or",
    }
)
_WORD = re.compile(r"[a-z0-9][a-z0-9'-]*")


def search_terms(question: str) -> str:
    """The topic words of a question, lowercased, in order. May be empty."""
    text = question.strip().lower()[:MAX_QUERY]
    text = _LEAD.sub("", text, count=1)
    words = [w for w in _WORD.findall(text) if w not in _FILLER]
    return " ".join(words)


def contains_phrase(text: str, phrase: str) -> bool:
    """Whole-word, case-insensitive phrase match ("ep" does not match "step")."""
    return re.search(rf"(?<![\w-]){re.escape(phrase.lower())}(?![\w-])", text.lower()) is not None
