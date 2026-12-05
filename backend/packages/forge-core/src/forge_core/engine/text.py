"""Text normalisation used before matching. Deterministic and locale-independent."""

import re
import unicodedata

_SPACE = re.compile(r"\s+")
_TRAILING = re.compile(r"[\s.!?]+$")
_QUOTES = str.maketrans({0x2018: "'", 0x2019: "'", 0x201C: '"', 0x201D: '"'})


def clean(text: str) -> str:
    """NFKC, straight quotes, single spaces, no trailing punctuation. Case is kept for values."""
    text = unicodedata.normalize("NFKC", text).translate(_QUOTES)
    return _TRAILING.sub("", _SPACE.sub(" ", text).strip())


def normalise(text: str) -> str:
    """``clean`` plus lower case: the form used for word lists and classification."""
    return clean(text).lower()


CANCEL_WORDS = frozenset({"cancel", "never mind", "nevermind", "stop", "forget it", "nothing"})
YES_WORDS = frozenset({"yes", "y", "yeah", "yep", "sure", "ok", "okay", "confirm", "do it"})
NO_WORDS = frozenset({"no", "n", "nope", "don't", "do not", "no thanks"})
