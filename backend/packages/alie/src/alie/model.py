"""The normalized element: what ALIE knows about one UI element, on any platform.

Adapters turn a WebElement, a Playwright handle, an Appium element or a desktop UI Automation
node into an ``ElementSnapshot``. Everything above the adapters (fingerprints, matching,
confidence, validation, reports) works only with snapshots, so it never depends on a framework.

Rules the model enforces, because snapshots are stored and may end up in reports:

- Only ``platform``, ``kind``, ``tag`` and the state flags are required. Nothing pretends a
  native app has DOM attributes.
- Text is whitespace-normalized and capped (``MAX_TEXT``); attribute maps are capped too.
- Input values and inline event handlers are never kept (``value``, ``on*``), and neither is
  ``style`` (noise for matching), so a typed value never leaks through its own field's snapshot.
  Visible text is not redacted: a page that echoes typed input into another element's text,
  label or name exposes it there. Redaction of reports and stored history is a separate layer.
- Snapshots serialize to plain JSON with a schema version; ``from_dict`` refuses unknown
  versions and wrong types instead of guessing.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any
from urllib.parse import urlsplit

from alie.kinds import ElementKind, Platform

SCHEMA_VERSION = 1
MAX_TEXT = 200
MAX_ATTRIBUTES = 40
MAX_ATTRIBUTE_VALUE = 200
MAX_CLASSES = 20
MAX_CONTEXT = 8
MAX_PATH = 1000

#: Attribute names never stored: input values, inline styles and event handlers.
DROPPED_ATTRIBUTES = frozenset({"value", "style", "password", "text-entry-value"})


class SnapshotFormatError(ValueError):
    """Stored or received snapshot data is not a valid snapshot of a known schema version."""


def normalize_text(value: str | None, limit: int = MAX_TEXT) -> str | None:
    """Collapse whitespace, trim, cap the length. Empty becomes ``None``."""
    if value is None:
        return None
    collapsed = " ".join(value.split())
    if not collapsed:
        return None
    return collapsed[:limit].rstrip() or None


def clean_attributes(attributes: Mapping[str, str] | None) -> Mapping[str, str]:
    """Keep the attributes worth matching on, capped, in a stable (sorted) order."""
    if not attributes:
        return MappingProxyType({})
    kept: dict[str, str] = {}
    for name in sorted(attributes):
        key = name.strip().lower()
        if not key or key in DROPPED_ATTRIBUTES or key.startswith("on"):
            continue
        text = normalize_text(str(attributes[name]), MAX_ATTRIBUTE_VALUE)
        if text is None:
            continue
        kept[key] = text
        if len(kept) >= MAX_ATTRIBUTES:
            break
    return MappingProxyType(kept)


@dataclass(frozen=True, slots=True)
class Bounds:
    """Position and size in the platform's own units (CSS pixels, device pixels, points)."""

    x: float
    y: float
    width: float
    height: float

    def __post_init__(self) -> None:
        if self.width < 0 or self.height < 0:
            raise ValueError("width and height cannot be negative")

    @property
    def center(self) -> tuple[float, float]:
        return (self.x + self.width / 2, self.y + self.height / 2)

    @property
    def area(self) -> float:
        return self.width * self.height

    def to_dict(self) -> dict[str, float]:
        return {"x": self.x, "y": self.y, "width": self.width, "height": self.height}

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Bounds:
        values: dict[str, float] = {}
        for key in ("x", "y", "width", "height"):
            value = data.get(key)
            if isinstance(value, bool) or not isinstance(value, int | float):
                raise SnapshotFormatError(f"bad bounds: {key} must be a number")
            if not math.isfinite(value):
                raise SnapshotFormatError(f"bad bounds: {key} must be finite")
            values[key] = float(value)
        try:
            return cls(**values)
        except (TypeError, ValueError) as exc:
            raise SnapshotFormatError(f"bad bounds: {exc}") from exc


@dataclass(frozen=True, slots=True)
class ElementSummary:
    """A short description of a related element (an ancestor or a neighbour), for context."""

    kind: ElementKind
    tag: str
    text: str | None = None
    accessible_name: str | None = None
    native_id: str | None = None
    accessibility_id: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "text", normalize_text(self.text, 80))
        object.__setattr__(self, "accessible_name", normalize_text(self.accessible_name, 80))

    def to_dict(self) -> dict[str, Any]:
        return _without_none(
            {
                "kind": self.kind.value,
                "tag": self.tag,
                "text": self.text,
                "accessible_name": self.accessible_name,
                "native_id": self.native_id,
                "accessibility_id": self.accessibility_id,
            }
        )

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> ElementSummary:
        return cls(
            kind=_kind(data.get("kind")),
            tag=_required_str(data, "tag"),
            text=_optional_str(data, "text"),
            accessible_name=_optional_str(data, "accessible_name"),
            native_id=_optional_str(data, "native_id"),
            accessibility_id=_optional_str(data, "accessibility_id"),
        )


@dataclass(frozen=True, slots=True, eq=True)
class ElementSnapshot:
    """One element, normalized. See the module docstring and docs/design/alie.md section 2.2.

    Field meanings across platforms:

    - ``tag``: the platform's raw type (``button``, ``android.widget.Button``,
      ``XCUIElementTypeButton``, ``Button`` for Windows UI Automation).
    - ``native_id``: the platform id (HTML ``id``, Android ``resource-id``, UIA ``RuntimeId``).
      Often generated and volatile; fingerprints judge that, the model just records it.
    - ``accessibility_id``: the id meant for tests (``data-testid`` or a configured test
      attribute, Android ``content-desc`` when used as an id, iOS accessibility identifier,
      UIA ``AutomationId``).
    - ``accessible_name``: what assistive technology announces (computed name, ``label``).
    - ``name``: a form field name (HTML ``name``); desktop and mobile usually leave it empty.
    - ``path``: an absolute XPath or hierarchy path at capture time. Brittle by nature;
      kept as evidence and as a structural signal, never trusted alone.
    - ``ancestors``: nearest first. ``neighbours``: siblings and the associated label.

    Snapshots are values: compare with ``==``; they are not hashable (``attributes`` is a map).
    """

    platform: Platform
    kind: ElementKind
    tag: str
    text: str | None = None
    accessible_name: str | None = None
    accessibility_id: str | None = None
    native_id: str | None = None
    name: str | None = None
    label: str | None = None
    placeholder: str | None = None
    classes: tuple[str, ...] = ()
    attributes: Mapping[str, str] = field(default_factory=lambda: MappingProxyType({}))
    path: str | None = None
    index_in_parent: int | None = None
    depth: int | None = None
    ancestors: tuple[ElementSummary, ...] = ()
    neighbours: tuple[ElementSummary, ...] = ()
    bounds: Bounds | None = None
    visible: bool = True
    enabled: bool = True
    selected: bool | None = None

    __hash__ = None  # type: ignore[assignment]

    def __post_init__(self) -> None:
        if not self.tag.strip():
            raise ValueError("an element snapshot needs its raw type in tag")
        for name in ("text", "accessible_name", "label", "placeholder"):
            object.__setattr__(self, name, normalize_text(getattr(self, name)))
        for name in ("accessibility_id", "native_id", "name"):
            object.__setattr__(self, name, normalize_text(getattr(self, name), MAX_ATTRIBUTE_VALUE))
        object.__setattr__(self, "classes", _clean_classes(self.classes))
        object.__setattr__(self, "attributes", clean_attributes(self.attributes))
        if self.path is not None:
            object.__setattr__(self, "path", self.path[:MAX_PATH] or None)
        object.__setattr__(self, "ancestors", tuple(self.ancestors)[:MAX_CONTEXT])
        object.__setattr__(self, "neighbours", tuple(self.neighbours)[:MAX_CONTEXT])
        if self.index_in_parent is not None and self.index_in_parent < 0:
            raise ValueError("index_in_parent cannot be negative")
        if self.depth is not None and self.depth < 0:
            raise ValueError("depth cannot be negative")

    @property
    def interactable(self) -> bool:
        return self.visible and self.enabled

    @property
    def best_name(self) -> str | None:
        """The most human description available: accessible name, label, text, placeholder."""
        return self.accessible_name or self.label or self.text or self.placeholder

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {
            "schema": SCHEMA_VERSION,
            "platform": self.platform.value,
            "kind": self.kind.value,
            "tag": self.tag,
            "text": self.text,
            "accessible_name": self.accessible_name,
            "accessibility_id": self.accessibility_id,
            "native_id": self.native_id,
            "name": self.name,
            "label": self.label,
            "placeholder": self.placeholder,
            "classes": list(self.classes) or None,
            "attributes": dict(self.attributes) or None,
            "path": self.path,
            "index_in_parent": self.index_in_parent,
            "depth": self.depth,
            "ancestors": [a.to_dict() for a in self.ancestors] or None,
            "neighbours": [n.to_dict() for n in self.neighbours] or None,
            "bounds": self.bounds.to_dict() if self.bounds else None,
            "visible": self.visible,
            "enabled": self.enabled,
            "selected": self.selected,
        }
        return _without_none(data)

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> ElementSnapshot:
        if not isinstance(data, Mapping):
            raise SnapshotFormatError("a snapshot must be a JSON object")
        if data.get("schema") != SCHEMA_VERSION:
            raise SnapshotFormatError(f"unsupported snapshot schema: {data.get('schema')!r}")
        platform = _platform(data.get("platform"))
        bounds = data.get("bounds")
        try:
            return cls(
                platform=platform,
                kind=_kind(data.get("kind")),
                tag=_required_str(data, "tag"),
                text=_optional_str(data, "text"),
                accessible_name=_optional_str(data, "accessible_name"),
                accessibility_id=_optional_str(data, "accessibility_id"),
                native_id=_optional_str(data, "native_id"),
                name=_optional_str(data, "name"),
                label=_optional_str(data, "label"),
                placeholder=_optional_str(data, "placeholder"),
                classes=tuple(_str_list(data, "classes")),
                attributes=_str_map(data, "attributes"),
                path=_optional_str(data, "path"),
                index_in_parent=_optional_int(data, "index_in_parent"),
                depth=_optional_int(data, "depth"),
                ancestors=tuple(
                    ElementSummary.from_dict(a) for a in _object_list(data, "ancestors")
                ),
                neighbours=tuple(
                    ElementSummary.from_dict(n) for n in _object_list(data, "neighbours")
                ),
                bounds=Bounds.from_dict(bounds) if bounds is not None else None,
                visible=_bool(data, "visible", True),
                enabled=_bool(data, "enabled", True),
                selected=_optional_bool(data, "selected"),
            )
        except ValueError as exc:
            if isinstance(exc, SnapshotFormatError):
                raise
            raise SnapshotFormatError(str(exc)) from exc


@dataclass(frozen=True, slots=True)
class ScreenContext:
    """Where the element lives: which application, which version, which screen.

    - ``app_id``: web origin (``https://shop.example``), Android package, iOS bundle id, or the
      desktop executable name.
    - ``screen_id``: a stable screen identity: URL path (no query or fragment), Android
      activity, or window/screen name. Matching history is kept per app and screen.
    """

    platform: Platform
    app_id: str
    screen_id: str
    app_version: str | None = None
    title: str | None = None
    viewport: Bounds | None = None

    def __post_init__(self) -> None:
        if not self.app_id.strip() or not self.screen_id.strip():
            raise ValueError("app_id and screen_id are required")
        object.__setattr__(self, "title", normalize_text(self.title))

    @classmethod
    def for_web(
        cls,
        url: str,
        *,
        title: str | None = None,
        app_version: str | None = None,
        viewport: Bounds | None = None,
    ) -> ScreenContext:
        """Context from a page URL. Query strings and fragments are dropped: they often hold
        tokens or personal data and rarely identify a different screen."""
        parts = urlsplit(url)
        if parts.scheme in {"http", "https"} and parts.hostname:
            host = f"[{parts.hostname}]" if ":" in parts.hostname else parts.hostname
            app_id = f"{parts.scheme}://{host}"
            if parts.port is not None:
                app_id += f":{parts.port}"
        elif parts.scheme == "file":
            app_id = "file://"
        else:
            raise ValueError("a web screen context needs an http(s) or file URL")
        return cls(
            platform=Platform.WEB,
            app_id=app_id,
            screen_id=parts.path or "/",
            app_version=app_version,
            title=title,
            viewport=viewport,
        )

    def to_dict(self) -> dict[str, Any]:
        return _without_none(
            {
                "schema": SCHEMA_VERSION,
                "platform": self.platform.value,
                "app_id": self.app_id,
                "screen_id": self.screen_id,
                "app_version": self.app_version,
                "title": self.title,
                "viewport": self.viewport.to_dict() if self.viewport else None,
            }
        )

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> ScreenContext:
        if not isinstance(data, Mapping) or data.get("schema") != SCHEMA_VERSION:
            raise SnapshotFormatError("unsupported screen context")
        try:
            viewport = data.get("viewport")
            return cls(
                platform=_platform(data.get("platform")),
                app_id=_required_str(data, "app_id"),
                screen_id=_required_str(data, "screen_id"),
                app_version=_optional_str(data, "app_version"),
                title=_optional_str(data, "title"),
                viewport=Bounds.from_dict(viewport) if viewport is not None else None,
            )
        except ValueError as exc:
            if isinstance(exc, SnapshotFormatError):
                raise
            raise SnapshotFormatError(str(exc)) from exc


# ---------- helpers ----------


def _clean_classes(classes: Iterable[str]) -> tuple[str, ...]:
    seen: list[str] = []
    for item in classes:
        for token in str(item).split():
            token = token[:MAX_ATTRIBUTE_VALUE]
            if token not in seen:
                seen.append(token)
            if len(seen) >= MAX_CLASSES:
                return tuple(seen)
    return tuple(seen)


def _without_none(data: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in data.items() if v is not None}


def _platform(value: object) -> Platform:
    try:
        return Platform(str(value))
    except ValueError as exc:
        raise SnapshotFormatError(f"unknown platform: {value!r}") from exc


def _kind(value: object) -> ElementKind:
    try:
        return ElementKind(str(value))
    except ValueError as exc:
        raise SnapshotFormatError(f"unknown element kind: {value!r}") from exc


def _required_str(data: Mapping[str, Any], key: str) -> str:
    value = data.get(key)
    if not isinstance(value, str) or not value:
        raise SnapshotFormatError(f"{key} must be a non-empty string")
    return value


def _optional_str(data: Mapping[str, Any], key: str) -> str | None:
    value = data.get(key)
    if value is None or isinstance(value, str):
        return value
    raise SnapshotFormatError(f"{key} must be a string")


def _optional_int(data: Mapping[str, Any], key: str) -> int | None:
    value = data.get(key)
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int):
        raise SnapshotFormatError(f"{key} must be an integer")
    return value


def _bool(data: Mapping[str, Any], key: str, default: bool) -> bool:
    value = data.get(key, default)
    if not isinstance(value, bool):
        raise SnapshotFormatError(f"{key} must be true or false")
    return value


def _optional_bool(data: Mapping[str, Any], key: str) -> bool | None:
    value = data.get(key)
    if value is None or isinstance(value, bool):
        return value
    raise SnapshotFormatError(f"{key} must be true, false or absent")


def _str_list(data: Mapping[str, Any], key: str) -> list[str]:
    value = data.get(key)
    if value is None:
        value = []
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise SnapshotFormatError(f"{key} must be a list of strings")
    return value


def _str_map(data: Mapping[str, Any], key: str) -> dict[str, str]:
    value = data.get(key)
    if value is None:
        value = {}
    if not isinstance(value, dict) or not all(
        isinstance(k, str) and isinstance(v, str) for k, v in value.items()
    ):
        raise SnapshotFormatError(f"{key} must be an object of strings")
    return value


def _object_list(data: Mapping[str, Any], key: str) -> list[Mapping[str, Any]]:
    value = data.get(key)
    if value is None:
        value = []
    if not isinstance(value, list) or not all(isinstance(v, dict) for v in value):
        raise SnapshotFormatError(f"{key} must be a list of objects")
    return value
