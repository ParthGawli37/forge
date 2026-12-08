"""An in-memory adapter: screens built from plain Python, no browser or device.

``FakeAdapter`` implements the full ``AutomationAdapter`` contract over a tree of ``FakeNode``.
It exists for two jobs:

1. Unit tests and benchmark scenarios for the intelligence core (fingerprints, matching,
   confidence, validation) that run in milliseconds and reproduce exactly.
2. A reference implementation of the contract that adapter authors can read.

It resolves every portable strategy the way a real driver would, plus a deliberately small
subset of XPath and CSS (documented on ``_match_xpath`` and ``_match_css``). Anything outside
that subset raises ``UnsupportedLocatorError`` rather than guessing.

Screens change with ``show(screen)``; handles from an earlier screen become stale, as they do
in a real browser after navigation.
"""

from __future__ import annotations

import re
import struct
import zlib
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field

from alie.adapter import (
    DEFAULT_INSPECT_LIMIT,
    Action,
    ActionKind,
    AdapterUnavailableError,
    Candidate,
    Capability,
    ElementState,
    InvalidLocatorError,
    NotInteractableError,
    StaleElementError,
    UnsupportedActionError,
    UnsupportedLocatorError,
)
from alie.kinds import (
    ElementKind,
    Platform,
    kind_from_android,
    kind_from_ios,
    kind_from_uia,
    kind_from_web,
)
from alie.locators import Locator, Strategy
from alie.model import (
    Bounds,
    ElementSnapshot,
    ElementSummary,
    ScreenContext,
)

ADAPTER_NAME = "fake"


def _png_chunk(kind: bytes, data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))


#: A valid 1x1 transparent PNG (built, not pasted, so its checksums are right), returned when
#: screenshots are enabled.
TINY_PNG = (
    b"\x89PNG\r\n\x1a\n"
    + _png_chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 6, 0, 0, 0))
    + _png_chunk(b"IDAT", zlib.compress(b"\x00\x00\x00\x00\x00"))
    + _png_chunk(b"IEND", b"")
)

type ActionHook = Callable[["FakeAdapter", Action], None]


@dataclass
class FakeNode:
    """One element. ``native_id`` is the platform id, ``accessibility_id`` the test id."""

    tag: str
    children: list[FakeNode] = field(default_factory=list)
    kind: ElementKind | None = None
    text: str | None = None
    accessible_name: str | None = None
    accessibility_id: str | None = None
    native_id: str | None = None
    name: str | None = None
    label: str | None = None
    placeholder: str | None = None
    classes: tuple[str, ...] = ()
    attributes: Mapping[str, str] = field(default_factory=dict)
    visible: bool = True
    enabled: bool = True
    selected: bool | None = None
    clickable: bool = False
    bounds: Bounds | None = None
    on_action: ActionHook | None = None
    typed: str = ""


def el(
    tag: str,
    *children: FakeNode,
    kind: ElementKind | None = None,
    text: str | None = None,
    accessible_name: str | None = None,
    test_id: str | None = None,
    id: str | None = None,
    name: str | None = None,
    label: str | None = None,
    placeholder: str | None = None,
    classes: str | Sequence[str] = (),
    attributes: Mapping[str, str] | None = None,
    visible: bool = True,
    enabled: bool = True,
    selected: bool | None = None,
    clickable: bool = False,
    bounds: Bounds | None = None,
    on_action: ActionHook | None = None,
) -> FakeNode:
    """Build a node: ``el("button", text="Pay", id="pay", classes="btn primary")``."""
    return FakeNode(
        tag=tag,
        children=list(children),
        kind=kind,
        text=text,
        accessible_name=accessible_name,
        accessibility_id=test_id,
        native_id=id,
        name=name,
        label=label,
        placeholder=placeholder,
        classes=tuple(classes.split()) if isinstance(classes, str) else tuple(classes),
        attributes=dict(attributes or {}),
        visible=visible,
        enabled=enabled,
        selected=selected,
        clickable=clickable,
        bounds=bounds,
        on_action=on_action,
    )


@dataclass(frozen=True)
class _Entry:
    node: FakeNode
    parent: int | None
    index_in_parent: int
    depth: int
    path: str
    kind: ElementKind
    visible: bool


class FakeScreen:
    """A screen: a context and a tree of nodes, flattened in document order."""

    def __init__(self, context: ScreenContext, root: FakeNode) -> None:
        self.context = context
        self.root = root
        self.entries: list[_Entry] = []
        self._flatten(root, parent=None, index=0, depth=0, parent_path="", parent_visible=True)

    @classmethod
    def web(cls, url: str, root: FakeNode, *, title: str | None = None) -> FakeScreen:
        return cls(ScreenContext.for_web(url, title=title), root)

    @classmethod
    def app(cls, platform: Platform, app_id: str, screen_id: str, root: FakeNode) -> FakeScreen:
        return cls(ScreenContext(platform=platform, app_id=app_id, screen_id=screen_id), root)

    @property
    def platform(self) -> Platform:
        return self.context.platform

    def _kind(self, node: FakeNode) -> ElementKind:
        if node.kind is not None:
            return node.kind
        match self.platform:
            case Platform.WEB:
                return kind_from_web(
                    node.tag, node.attributes.get("role"), node.attributes.get("type")
                )
            case Platform.ANDROID:
                return kind_from_android(node.tag, clickable=node.clickable)
            case Platform.IOS:
                return kind_from_ios(node.tag)
            case Platform.DESKTOP:
                return kind_from_uia(node.tag)

    def _flatten(
        self,
        node: FakeNode,
        *,
        parent: int | None,
        index: int,
        depth: int,
        parent_path: str,
        parent_visible: bool,
    ) -> None:
        # XPath-style path: position among siblings with the same tag, counted from 1.
        same_tag_position = 1
        if parent is not None:
            siblings = self.entries[parent].node.children
            same_tag_position = sum(1 for s in siblings[:index] if s.tag == node.tag) + 1
        path = f"{parent_path}/{node.tag}[{same_tag_position}]"
        visible = parent_visible and node.visible
        position = len(self.entries)
        self.entries.append(_Entry(node, parent, index, depth, path, self._kind(node), visible))
        for i, child in enumerate(node.children):
            self._flatten(
                child,
                parent=position,
                index=i,
                depth=depth + 1,
                parent_path=path,
                parent_visible=visible,
            )


@dataclass(frozen=True, slots=True)
class FakeHandle:
    generation: int
    position: int


class FakeAdapter:
    """``AutomationAdapter[FakeHandle]`` over ``FakeScreen`` trees. See the module docstring."""

    def __init__(
        self,
        screen: FakeScreen,
        *,
        screenshots: bool = False,
        inspect: bool = True,
    ) -> None:
        self._screen = screen
        self._generation = 0
        self._capabilities = {Capability.HOVER, Capability.SELECT_OPTION}
        if screenshots:
            self._capabilities.add(Capability.SCREENSHOT)
        if inspect:
            self._capabilities.add(Capability.INSPECT)
        self.actions: list[tuple[str, Action]] = []
        self.available = True

    # ----- test controls -----

    def show(self, screen: FakeScreen) -> None:
        """Navigate to ``screen``. Earlier handles become stale."""
        self._screen = screen
        self._generation += 1

    @property
    def screen(self) -> FakeScreen:
        return self._screen

    # ----- contract -----

    @property
    def name(self) -> str:
        return ADAPTER_NAME

    @property
    def platform(self) -> Platform:
        return self._screen.platform

    @property
    def capabilities(self) -> frozenset[Capability]:
        return frozenset(self._capabilities)

    def find_all(self, locator: Locator) -> Sequence[FakeHandle]:
        self._check_available()
        if not locator.supported_on(self.platform):
            raise UnsupportedLocatorError(
                ADAPTER_NAME, f"{locator.strategy.value} is not available on {self.platform}"
            )
        matcher = self._matcher(locator)
        return [
            FakeHandle(self._generation, i)
            for i, entry in enumerate(self._screen.entries)
            if matcher(entry)
        ]

    def snapshot(self, handle: FakeHandle) -> ElementSnapshot:
        entry = self._entry(handle)
        entries = self._screen.entries
        ancestors: list[ElementSummary] = []
        parent = entry.parent
        while parent is not None:
            ancestors.append(_summary(entries[parent]))
            parent = entries[parent].parent
        neighbours: list[ElementSummary] = []
        if entry.parent is not None:
            siblings = [i for i, e in enumerate(entries) if e.parent == entry.parent]
            here = siblings.index(handle.position)
            for i in siblings[max(0, here - 2) : here] + siblings[here + 1 : here + 3]:
                neighbours.append(_summary(entries[i]))
        node = entry.node
        return ElementSnapshot(
            platform=self.platform,
            kind=entry.kind,
            tag=node.tag,
            text=node.text,
            accessible_name=node.accessible_name or node.label,
            accessibility_id=node.accessibility_id,
            native_id=node.native_id,
            name=node.name,
            label=node.label,
            placeholder=node.placeholder,
            classes=node.classes,
            attributes=node.attributes,
            path=entry.path,
            index_in_parent=entry.index_in_parent,
            depth=entry.depth,
            ancestors=tuple(ancestors),
            neighbours=tuple(neighbours),
            bounds=node.bounds,
            visible=entry.visible,
            enabled=node.enabled,
            selected=node.selected,
        )

    def state(self, handle: FakeHandle) -> ElementState:
        entry = self._entry(handle)
        return ElementState(entry.visible, entry.node.enabled, entry.node.selected)

    def inspect(
        self,
        *,
        kinds: frozenset[ElementKind] | None = None,
        limit: int = DEFAULT_INSPECT_LIMIT,
    ) -> Sequence[Candidate[FakeHandle]]:
        self._check_available()
        if Capability.INSPECT not in self._capabilities:
            raise UnsupportedActionError(ADAPTER_NAME, "inspect is switched off")
        found: list[Candidate[FakeHandle]] = []
        for i, entry in enumerate(self._screen.entries):
            if len(found) >= limit:
                break
            if kinds is not None and entry.kind not in kinds:
                continue
            handle = FakeHandle(self._generation, i)
            found.append(Candidate(handle, self.snapshot(handle)))
        return found

    def perform(self, handle: FakeHandle, action: Action) -> None:
        entry = self._entry(handle)
        if not entry.visible:
            raise NotInteractableError(ADAPTER_NAME, "element is hidden")
        if not entry.node.enabled:
            raise NotInteractableError(ADAPTER_NAME, "element is disabled")
        if action.kind in {ActionKind.TYPE_TEXT, ActionKind.CLEAR}:
            if entry.kind is not ElementKind.TEXT_INPUT:
                raise UnsupportedActionError(ADAPTER_NAME, f"cannot {action.kind} a {entry.kind}")
            entry.node.typed = (
                "" if action.kind is ActionKind.CLEAR else entry.node.typed + (action.text or "")
            )
        if action.kind is ActionKind.SELECT_OPTION and entry.kind is not ElementKind.SELECT:
            raise UnsupportedActionError(ADAPTER_NAME, f"cannot select an option in {entry.kind}")
        self.actions.append((entry.path, action))
        if entry.node.on_action is not None:
            entry.node.on_action(self, action)

    def screenshot(self) -> bytes | None:
        self._check_available()
        return TINY_PNG if Capability.SCREENSHOT in self._capabilities else None

    def context(self) -> ScreenContext:
        self._check_available()
        return self._screen.context

    # ----- internals -----

    def _check_available(self) -> None:
        if not self.available:
            raise AdapterUnavailableError(ADAPTER_NAME, "session closed")

    def _entry(self, handle: FakeHandle) -> _Entry:
        self._check_available()
        if handle.generation != self._generation or handle.position >= len(self._screen.entries):
            raise StaleElementError(ADAPTER_NAME, "element is no longer on the screen")
        return self._screen.entries[handle.position]

    def _matcher(self, locator: Locator) -> Callable[[_Entry], bool]:
        value = locator.value
        web = self.platform is Platform.WEB
        match locator.strategy:
            case Strategy.ID:
                return lambda e: e.node.native_id == value
            case Strategy.NAME:
                return lambda e: e.node.name == value
            case Strategy.TEST_ID | Strategy.ACCESSIBILITY_ID:
                return lambda e: e.node.accessibility_id == value
            case Strategy.CLASS_NAME if web:
                return lambda e: value in e.node.classes
            case Strategy.CLASS_NAME:
                return lambda e: e.node.tag == value
            case Strategy.TAG_NAME:
                return lambda e: e.node.tag.lower() == value.lower()
            case Strategy.TEXT:
                wanted = _lookup_text(value)
                return lambda e: _lookup_text(e.node.text) == wanted
            case Strategy.LINK_TEXT:
                wanted = _lookup_text(value)
                return lambda e: e.kind is ElementKind.LINK and _lookup_text(e.node.text) == wanted
            case Strategy.PARTIAL_LINK_TEXT:
                return lambda e: e.kind is ElementKind.LINK and value in (e.node.text or "")
            case Strategy.ROLE:
                kind, role_name = locator.role_parts
                return lambda e: (
                    e.kind is kind
                    and (role_name is None or _lookup_name(e.node) == _lookup_text(role_name))
                )
            case Strategy.XPATH:
                return _match_xpath(value, self.platform)
            case Strategy.CSS:
                return _match_css(value)
            case _:
                raise UnsupportedLocatorError(
                    ADAPTER_NAME, f"the fake adapter does not evaluate {locator.strategy.value}"
                )


def _lookup_text(value: str | None) -> str | None:
    """Whitespace-normalized but not length-capped: the cap protects stored snapshots, and
    applying it to lookups would let two long texts with the same prefix match one locator."""
    if value is None:
        return None
    return " ".join(value.split()) or None


def _lookup_name(node: FakeNode) -> str | None:
    return _lookup_text(node.accessible_name or node.label or node.text or node.placeholder)


def _summary(entry: _Entry) -> ElementSummary:
    node = entry.node
    return ElementSummary(
        kind=entry.kind,
        tag=node.tag,
        text=node.text,
        accessible_name=node.accessible_name or node.label,
        native_id=node.native_id,
        accessibility_id=node.accessibility_id,
    )


def _attribute(node: FakeNode, name: str, platform: Platform) -> str | None:
    """Attribute lookup with the platform's own names for the normalized fields."""
    aliases: dict[str, str | None] = {
        "id": node.native_id,
        "resource-id": node.native_id,
        "name": node.name,
        "class": " ".join(node.classes) or None,
        "data-testid": node.accessibility_id,
        "content-desc": node.accessibility_id,
        "aria-label": node.accessible_name,
        "placeholder": node.placeholder,
    }
    if platform is not Platform.WEB:
        aliases["class"] = node.tag
        aliases["text"] = node.text
    if name in aliases:
        return aliases[name]
    return node.attributes.get(name)


def _balanced(expression: str) -> bool:
    """Brackets, parentheses and quotes are closed: a cheap syntax check, like a driver's."""
    closing = {"]": "[", ")": "("}
    stack: list[str] = []
    quote: str | None = None
    for char in expression:
        if quote is not None:
            if char == quote:
                quote = None
        elif char in "\"'":
            quote = char
        elif char in "[(":
            stack.append(char)
        elif char in closing and (not stack or stack.pop() != closing[char]):
            return False
    return quote is None and not stack


_XPATH_ABSOLUTE = re.compile(r"^(/[A-Za-z_][\w.\-]*\[\d+\])+$")
_XPATH_SIMPLE = re.compile(
    r"""^//(?P<tag>\*|[A-Za-z_][\w.\-]*)
        (?:\[(?:@(?P<attr>[\w\-:]+)|(?P<text>text\(\)))\s*=\s*(?P<q>["'])(?P<value>(?:(?!(?P=q)).)*)(?P=q)\])?$""",
    re.VERBOSE,
)


def _match_xpath(xpath: str, platform: Platform) -> Callable[[_Entry], bool]:
    """Supports absolute paths as the fake writes them (``/html[1]/body[1]/button[2]``) and
    ``//tag``, ``//tag[@attr='v']``, ``//tag[text()='v']`` (``*`` for any tag)."""
    if not _balanced(xpath):
        raise InvalidLocatorError(ADAPTER_NAME, f"malformed xpath: {xpath}")
    if _XPATH_ABSOLUTE.match(xpath):
        return lambda e: e.path == xpath
    simple = _XPATH_SIMPLE.match(xpath)
    if simple is None:
        raise UnsupportedLocatorError(ADAPTER_NAME, f"xpath outside the fake's subset: {xpath}")
    tag, attr, value = simple["tag"], simple["attr"], simple["value"]
    use_text = simple["text"] is not None

    def match(e: _Entry) -> bool:
        if tag != "*" and e.node.tag != tag:
            return False
        if use_text:
            return _lookup_text(e.node.text) == _lookup_text(value)
        if attr is not None:
            return _attribute(e.node, attr, platform) == value
        return True

    return match


_CSS_COMPOUND = re.compile(
    r"""^(?P<tag>[A-Za-z][\w\-]*|\*)?
        (?P<rest>(?:\#[\w\-]+|\.[\w\-]+|\[[\w\-]+(?:=(?:"[^"]*"|'[^']*'|[\w\-]+))?\])*)$""",
    re.VERBOSE,
)
_CSS_PART = re.compile(
    r"""\#(?P<id>[\w\-]+)|\.(?P<cls>[\w\-]+)|\[(?P<attr>[\w\-]+)(?:=(?P<value>"[^"]*"|'[^']*'|[\w\-]+))?\]"""
)


def _match_css(selector: str) -> Callable[[_Entry], bool]:
    """Supports one compound selector: ``tag``, ``#id``, ``.class``, ``[attr]``,
    ``[attr="v"]`` in any combination (``button.primary[type=submit]``). No combinators."""
    selector = selector.strip()
    if not _balanced(selector):
        raise InvalidLocatorError(ADAPTER_NAME, f"malformed css selector: {selector}")
    compound = _CSS_COMPOUND.match(selector)
    if not selector or compound is None:
        raise UnsupportedLocatorError(ADAPTER_NAME, f"css outside the fake's subset: {selector}")
    tag = compound["tag"]
    parts = list(_CSS_PART.finditer(compound["rest"] or ""))

    def match(e: _Entry) -> bool:
        node = e.node
        if tag not in {None, "*"} and node.tag.lower() != tag.lower():
            return False
        for part in parts:
            if part["id"] is not None and node.native_id != part["id"]:
                return False
            if part["cls"] is not None and part["cls"] not in node.classes:
                return False
            if part["attr"] is not None:
                actual = _attribute(node, part["attr"], Platform.WEB)
                if actual is None:
                    return False
                expected = part["value"]
                if expected is not None and actual != _unquote(expected):
                    return False
        return True

    return match


def _unquote(value: str) -> str:
    """Remove one enclosing pair of matching quotes, and nothing else."""
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        return value[1:-1]
    return value
