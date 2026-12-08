"""Reading an Android screen: the UiAutomator2 view hierarchy that Appium returns as XML.

The Android driver finds elements here, in plain Python, instead of asking Appium for the first
element that fits: every visible node is checked, so a target that matches two elements is
refused rather than guessed (the same rule as the browser, ADR 0035).

A target such as ``"Sign in"`` is tried as the visible text, the accessibility label
(content-desc), the resource id (``login_button`` matches "Login button"), the hint of a field
and the label in front of a field, in that order. The first strategy with exactly one visible
match wins and the report says which one it was. Explicit prefixes pin one strategy:
``id=``, ``desc=`` and ``text=``.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from collections.abc import Callable, Iterator
from dataclasses import dataclass

MAX_SOURCE_BYTES = 8 * 1024 * 1024
_BOUNDS = re.compile(r"^\[(-?\d+),(-?\d+)\]\[(-?\d+),(-?\d+)\]$")
_EDITABLE = ("EditText", "AutoCompleteTextView", "SearchView")


class SourceError(ValueError):
    """The device returned something that is not a view hierarchy."""


@dataclass(frozen=True, slots=True)
class Node:
    order: int  # position in document order
    parent: int | None  # order of the parent node
    xpath: str
    cls: str
    text: str
    desc: str
    resource_id: str
    hint: str
    bounds: tuple[int, int, int, int]  # left, top, right, bottom
    clickable: bool
    checkable: bool
    checked: bool
    enabled: bool
    password: bool
    scrollable: bool
    displayed: bool

    @property
    def editable(self) -> bool:
        return any(self.cls.endswith(name) for name in _EDITABLE)

    @property
    def id_name(self) -> str:
        """``com.app:id/login_button`` -> ``login_button``."""
        return self.resource_id.rpartition("/")[2]

    @property
    def center(self) -> tuple[int, int]:
        left, top, right, bottom = self.bounds
        return (left + right) // 2, (top + bottom) // 2

    @property
    def area(self) -> int:
        left, top, right, bottom = self.bounds
        return max(0, right - left) * max(0, bottom - top)

    def label(self) -> str:
        """How the node reads in an error message or the inspect list."""
        kind = self.cls.rpartition(".")[2] or "node"
        name = self.text or self.desc or self.hint or self.id_name
        return f'{kind} "{name}"' if name else kind


class Screen:
    """One parsed hierarchy."""

    def __init__(self, nodes: list[Node]) -> None:
        self.nodes = nodes
        self.size = nodes[0].bounds if nodes else (0, 0, 0, 0)

    def visible(self) -> list[Node]:
        right, bottom = self.size[2], self.size[3]
        return [
            n
            for n in self.nodes
            if n.displayed
            and n.area > 0
            and n.bounds[0] < right
            and n.bounds[1] < bottom
            and n.bounds[2] > 0
            and n.bounds[3] > 0
        ]

    def parent(self, node: Node) -> Node | None:
        return None if node.parent is None else self.nodes[node.parent]

    def ancestors(self, node: Node) -> Iterator[Node]:
        current = self.parent(node)
        while current is not None:
            yield current
            current = self.parent(current)

    def children(self, node: Node) -> list[Node]:
        return [n for n in self.nodes if n.parent == node.order]

    def clickable_for(self, node: Node) -> Node:
        """A label inside a tappable row: tap the row. Falls back to the node itself."""
        if node.clickable:
            return node
        return next((a for a in self.ancestors(node) if a.clickable), node)

    def checkable_for(self, node: Node) -> Node | None:
        """The checkbox or switch that a target names: itself, its row, or the one checkable
        element next to its label."""
        if node.checkable:
            return node
        for ancestor in self.ancestors(node):
            if ancestor.checkable:
                return ancestor
        parent = self.parent(node)
        if parent is None:
            return None
        shown = {n.order for n in self.visible()}
        nearby = [n for n in self.subtree(parent) if n.checkable and n.order in shown]
        return nearby[0] if len(nearby) == 1 else None

    def field_after(self, label: Node) -> Node | None:
        """The first field after a label, inside the label's parent or grandparent."""
        shown = {n.order for n in self.visible()}
        scope = self.parent(label)
        for _ in range(2):
            if scope is None:
                return None
            fields = [
                n
                for n in self.subtree(scope)
                if n.editable and n.order > label.order and n.order in shown
            ]
            if fields:
                return fields[0]
            scope = self.parent(scope)
        return None

    def subtree(self, root: Node) -> list[Node]:
        inside = {root.order}
        found = []
        for node in self.nodes[root.order + 1 :]:
            if node.parent in inside:
                inside.add(node.order)
                found.append(node)
        return found

    def shows(self, text: str) -> bool:
        wanted = normalise(text)
        return any(
            wanted in normalise(n.text) or wanted in normalise(n.desc) for n in self.visible()
        )


def normalise(text: str) -> str:
    return " ".join(text.split()).casefold()


def _id_words(name: str) -> str:
    return normalise(re.sub(r"[_\-.]+", " ", name))


def _flag(element: ET.Element, name: str) -> bool:
    return element.get(name, "false") == "true"


def parse_source(xml: str) -> Screen:
    """Parse the hierarchy. Entity declarations are refused: a hierarchy never has them, and
    refusing them rules out entity-expansion tricks from a hostile app's text."""
    if len(xml.encode("utf-8", "ignore")) > MAX_SOURCE_BYTES:
        raise SourceError("the screen hierarchy is too large to read")
    if "<!DOCTYPE" in xml or "<!ENTITY" in xml:
        raise SourceError("the screen hierarchy declares entities")
    try:
        root = ET.fromstring(xml)  # noqa: S314 - see above
    except ET.ParseError as exc:
        raise SourceError(f"the screen hierarchy is not valid XML: {exc}") from None
    nodes: list[Node] = []

    def walk(element: ET.Element, path: str, parent: int | None) -> None:
        seen: dict[str, int] = {}
        for child in element:
            seen[child.tag] = seen.get(child.tag, 0) + 1
            child_path = f"{path}/{child.tag}[{seen[child.tag]}]"
            match = _BOUNDS.match(child.get("bounds", ""))
            bounds = tuple(int(g) for g in match.groups()) if match else (0, 0, 0, 0)
            node = Node(
                order=len(nodes),
                parent=parent,
                xpath=child_path,
                cls=child.get("class", child.tag),
                text=child.get("text", ""),
                desc=child.get("content-desc", ""),
                resource_id=child.get("resource-id", ""),
                hint=child.get("hint", ""),
                bounds=(bounds[0], bounds[1], bounds[2], bounds[3]),
                clickable=_flag(child, "clickable") or _flag(child, "long-clickable"),
                checkable=_flag(child, "checkable"),
                checked=_flag(child, "checked"),
                enabled=child.get("enabled", "true") != "false",
                password=_flag(child, "password"),
                scrollable=_flag(child, "scrollable"),
                displayed=child.get("displayed", "true") != "false",
            )
            nodes.append(node)
            walk(child, child_path, node.order)

    walk(root, "/" + root.tag, None)
    return Screen(nodes)


# ---- strategies ---------------------------------------------------------------------------

Match = Callable[[Screen, Node, str], Node | None]


def _equals(attr: Callable[[Node], str]) -> Match:
    return lambda _s, n, t: n if attr(n) and normalise(attr(n)) == t else None


def _contains(attr: Callable[[Node], str]) -> Match:
    return lambda _s, n, t: n if attr(n) and t in normalise(attr(n)) else None


def _by_id(_s: Screen, n: Node, t: str) -> Node | None:
    if not n.resource_id:
        return None
    return n if normalise(n.resource_id) == t or _id_words(n.id_name) == _id_words(t) else None


def _field_labelled(s: Screen, n: Node, t: str) -> Node | None:
    if n.editable or normalise(n.text) != t:
        return None
    return s.field_after(n)


def _only_fields(match: Match) -> Match:
    def check(s: Screen, n: Node, t: str) -> Node | None:
        found = match(s, n, t)
        return found if found is not None and found.editable else None

    return check


Strategy = tuple[str, Match]

CLICK: list[Strategy] = [
    ("exact text", _equals(lambda n: n.text)),
    ("accessibility label", _equals(lambda n: n.desc)),
    ("resource id", _by_id),
    ("hint", _equals(lambda n: n.hint)),
    ("text containing", _contains(lambda n: n.text)),
    ("accessibility label containing", _contains(lambda n: n.desc)),
]
FIELD: list[Strategy] = [
    ("hint", _only_fields(_equals(lambda n: n.hint))),
    ("label", _field_labelled),
    ("accessibility label", _only_fields(_equals(lambda n: n.desc))),
    ("resource id", _only_fields(_by_id)),
    ("current text", _only_fields(_equals(lambda n: n.text))),
    ("hint containing", _only_fields(_contains(lambda n: n.hint))),
]
VISIBLE: list[Strategy] = [*CLICK[:4], FIELD[1], *CLICK[4:]]

PREFIXES: dict[str, Match] = {
    "id": lambda _s, n, t: n if n.resource_id and t in (n.resource_id, n.id_name) else None,
    "desc": lambda _s, n, t: n if n.desc == t else None,
    "text": lambda _s, n, t: n if n.text == t else None,
}


class Ambiguous(LookupError):
    def __init__(self, label: str, matches: list[Node]) -> None:
        self.label = label
        self.matches = matches
        super().__init__(label)


def find(screen: Screen, target: str, strategies: list[Strategy]) -> tuple[Node, str] | None:
    """The one visible node a target names, and the strategy that found it. ``None`` when
    nothing matches; ``Ambiguous`` when the first strategy that matches finds several."""
    prefix, sep, rest = target.partition("=")
    if sep and prefix in PREFIXES and rest:
        pinned = PREFIXES[prefix]
        if strategies is FIELD:  # a pinned target still has to be a field to type into
            pinned = _only_fields(pinned)
        strategies = [(f"{prefix}=", pinned)]
        wanted = rest
    else:
        wanted = normalise(target)
    visible = screen.visible()
    for label, match in strategies:
        found: dict[int, Node] = {}
        for node in visible:
            hit = match(screen, node, wanted)
            if hit is not None:
                found[hit.order] = hit  # a label and its field can both lead to one field
        if len(found) == 1:
            return next(iter(found.values())), label
        if found:
            raise Ambiguous(label, list(found.values()))
    return None


def interesting(screen: Screen) -> list[Node]:
    """What a tester can act on or check: fields, checkboxes, tappable things and text."""
    return [
        n
        for n in screen.visible()
        if n.editable or n.checkable or ((n.clickable or n.text or n.desc) and n.enabled)
        if n.text or n.desc or n.hint or n.resource_id or n.editable
    ]


def _quote(text: str) -> str:
    """Quoted the way the scenario parser reads it back, exactly (no whitespace collapsed)."""
    out = text.replace("\\", "\\\\").replace('"', '\\"')
    out = out.replace("\n", "\\n").replace("\r", "\\r").replace("\t", "\\t")
    return '"' + out + '"'


def suggest(screen: Screen, node: Node) -> str:
    """A scenario line for ``node``, using the first name that finds exactly this node again.
    Ends with ``# not unique`` when no name does (give the element an id or a label)."""
    if node.editable:
        verb, strategies, fmt = "type", FIELD, 'type "..." into {}'
    elif node.checkable:
        verb, strategies, fmt = "check", CLICK, "check {}"
    elif node.clickable:
        verb, strategies, fmt = "tap", CLICK, "tap {}"
    else:
        verb, strategies, fmt = "expect", VISIBLE, "expect {} to be visible"
    names = [node.text, node.desc, node.hint]
    if node.editable:
        labels = [n.text for n in screen.visible() if n.text and screen.field_after(n) == node]
        names = [node.hint, *labels[-1:], node.desc, node.text]
    elif not node.text and not node.desc:  # named by the text inside it, or beside it
        scope = screen.parent(node) if node.checkable else node
        if scope is not None:
            names += [n.text for n in screen.subtree(scope) if n.text]
    names += [
        f"desc={node.desc}" if node.desc else "",
        f"id={node.id_name}" if node.id_name else "",
    ]
    wanted = screen.checkable_for(node) if verb == "check" else node
    for name in names:
        if not name:
            continue
        try:
            found = find(screen, name, strategies)
        except Ambiguous:
            continue
        if found is None:
            continue
        hit = found[0]
        if verb == "tap":
            hit = screen.clickable_for(hit)
            wanted = screen.clickable_for(node)
        if verb == "check":
            hit = screen.checkable_for(hit) or hit
        if wanted is not None and hit.order == wanted.order:
            return fmt.format(_quote(name))
    fallback = node.text or node.desc or node.hint or node.id_name or node.cls
    return fmt.format(_quote(fallback)) + "  # not unique"
