"""Entity extraction: typed values found in a message, then replaced by placeholders.

Replacing "Checkout" with ``{project}`` before classification ("delexicalisation") means the
classifier learns "how many test cases in {project}" once, for every project name.
"""

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from forge_core.engine.text import normalise


@dataclass(frozen=True, slots=True)
class Entity:
    type: str
    value: str
    start: int
    end: int


# Generic entities every product can use. Products add vocabularies (gazetteers) per turn.
_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("quoted", re.compile(r"\"([^\"]{1,200})\"|'([^']{1,200})'")),
    ("uuid", re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b", re.I)),
    (
        "range",
        re.compile(
            r"\b(?:between|from)\s+(-?\d+(?:\.\d+)?)\s+(?:and|to)\s+(-?\d+(?:\.\d+)?)\b", re.I
        ),
    ),
    ("number", re.compile(r"(?<![\w.-])-?\d+(?:\.\d+)?(?![\w.])")),
]


def extract(text: str, vocabularies: Mapping[str, Iterable[str]] = {}) -> list[Entity]:
    """Find entities; longest vocabulary match wins; matches never overlap."""
    found: list[Entity] = []
    taken: list[tuple[int, int]] = []

    def free(start: int, end: int) -> bool:
        return all(end <= s or start >= e for s, e in taken)

    def add(entity: Entity) -> None:
        found.append(entity)
        taken.append((entity.start, entity.end))

    lowered = text.lower()
    # Vocabulary terms, longest first, so "Checkout v2" beats "Checkout".
    terms = sorted(
        (
            (etype, term)
            for etype, values in vocabularies.items()
            for term in values
            if term.strip()
        ),
        key=lambda item: -len(item[1]),
    )
    for etype, term in terms:
        pattern = re.compile(rf"(?<!\w){re.escape(term.lower())}(?!\w)")
        for m in pattern.finditer(lowered):
            if free(m.start(), m.end()):
                add(Entity(etype, term, m.start(), m.end()))

    for etype, pattern in _PATTERNS:
        for m in pattern.finditer(text):
            if not free(m.start(), m.end()):
                continue
            if etype == "quoted":
                add(Entity("quoted", m.group(1) or m.group(2), m.start(), m.end()))
            elif etype == "range":
                add(Entity("range", f"{m.group(1)}..{m.group(2)}", m.start(), m.end()))
            else:
                add(Entity(etype, m.group(0), m.start(), m.end()))
    return sorted(found, key=lambda e: e.start)


def delexicalise(text: str, entities: Iterable[Entity]) -> str:
    """Replace each entity span with ``{type}`` for the classifier."""
    out, last = [], 0
    for e in sorted(entities, key=lambda e: e.start):
        out += [text[last : e.start], f"{{{e.type}}}"]
        last = e.end
    out.append(text[last:])
    return normalise("".join(out))


def first_of(entities: Iterable[Entity]) -> dict[str, str]:
    """The first value of each entity type, as slots."""
    slots: dict[str, str] = {}
    for e in entities:
        slots.setdefault(e.type, e.value)
    return slots
