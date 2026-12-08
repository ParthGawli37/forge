"""The adapter contract: everything ALIE needs from an automation framework, and nothing more.

The intelligence core talks to Selenium, Playwright, Appium or a desktop driver only through
``AutomationAdapter``. An adapter:

- finds elements for a ``Locator`` (an empty result is normal, not an error);
- describes an element as a normalized ``ElementSnapshot``;
- lists the candidate elements on the current screen (``inspect``), which healing scores;
- reports fresh visibility and enabled state;
- performs a small set of actions;
- captures a screenshot and the screen context;
- raises only ``AdapterError`` subclasses, so a driver's own exception types never reach the
  core.

Handles are opaque to the core: whatever the framework uses (a WebElement, an ElementHandle).
The contract is synchronous because Selenium, Appium and the desktop drivers are; an async
adapter can wrap its calls. Every adapter must pass ``alie.testing.contract``.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Protocol, runtime_checkable

from alie.kinds import ElementKind, Platform
from alie.locators import Locator
from alie.model import ElementSnapshot, ScreenContext

DEFAULT_INSPECT_LIMIT = 500


class Capability(StrEnum):
    """Optional abilities. The core checks these before relying on them."""

    INSPECT = "inspect"
    SCREENSHOT = "screenshot"
    HOVER = "hover"
    SELECT_OPTION = "select_option"


class ActionKind(StrEnum):
    CLICK = "click"
    TYPE_TEXT = "type_text"
    CLEAR = "clear"
    SELECT_OPTION = "select_option"
    HOVER = "hover"
    SUBMIT = "submit"


@dataclass(frozen=True, slots=True)
class Action:
    """An action to perform. ``text`` (typed text or the option to select) is kept out of
    ``repr`` because it may be a password or personal data."""

    kind: ActionKind
    text: str | None = field(default=None, repr=False)

    def __post_init__(self) -> None:
        needs_text = self.kind in {ActionKind.TYPE_TEXT, ActionKind.SELECT_OPTION}
        if needs_text and self.text is None:
            raise ValueError(f"{self.kind.value} needs text")
        if not needs_text and self.text is not None:
            raise ValueError(f"{self.kind.value} takes no text")


@dataclass(frozen=True, slots=True)
class ElementState:
    visible: bool
    enabled: bool
    selected: bool | None = None

    @property
    def interactable(self) -> bool:
        return self.visible and self.enabled


@dataclass(frozen=True, slots=True)
class Candidate[H]:
    """An element found by ``inspect``: the adapter's handle and its snapshot."""

    handle: H
    snapshot: ElementSnapshot


# ---------- errors ----------


class AdapterError(Exception):
    """Base class for every error an adapter raises.

    ``cause`` names the framework's exception type (for reports and debugging) without
    exposing the exception object, which may hold driver internals or page data.
    """

    def __init__(self, adapter: str, message: str, *, cause: str | None = None) -> None:
        super().__init__(f"{adapter}: {message}")
        self.adapter = adapter
        self.message = message
        self.cause = cause


class UnsupportedLocatorError(AdapterError):
    """The strategy does not exist on this platform or in this adapter."""


class InvalidLocatorError(AdapterError):
    """The framework rejected the locator's syntax (a broken XPath or CSS selector)."""


class StaleElementError(AdapterError):
    """The handle no longer points at an element on the screen."""


class NotInteractableError(AdapterError):
    """The element exists but cannot take the action (hidden, disabled, covered)."""


class UnsupportedActionError(AdapterError):
    """This adapter or element cannot perform this kind of action."""


class AdapterUnavailableError(AdapterError):
    """The driver session is gone or unreachable. Nothing else will work either."""


# ---------- the contract ----------


@runtime_checkable
class AutomationAdapter[H](Protocol):
    """See the module docstring. ``H`` is the framework's element handle type."""

    @property
    def name(self) -> str:
        """Stable adapter name for reports, e.g. ``selenium`` or ``fake``."""
        ...

    @property
    def platform(self) -> Platform: ...

    @property
    def capabilities(self) -> frozenset[Capability]: ...

    def find_all(self, locator: Locator) -> Sequence[H]:
        """Every element matching ``locator`` right now, in document order; empty if none.

        Raises ``UnsupportedLocatorError`` for a strategy this platform lacks and
        ``InvalidLocatorError`` for a malformed value. Does not wait: waiting is the test's
        policy, not the adapter's.
        """
        ...

    def snapshot(self, handle: H) -> ElementSnapshot:
        """Describe one element, including ancestors and neighbours. ``StaleElementError``
        if it has gone."""
        ...

    def state(self, handle: H) -> ElementState:
        """Fresh visibility and enabled state, cheaper than a full snapshot."""
        ...

    def inspect(
        self,
        *,
        kinds: frozenset[ElementKind] | None = None,
        limit: int = DEFAULT_INSPECT_LIMIT,
    ) -> Sequence[Candidate[H]]:
        """Candidate elements on the current screen, optionally only of some kinds, at most
        ``limit``, in document order. Hidden elements are included (validation decides).
        Requires ``Capability.INSPECT``."""
        ...

    def perform(self, handle: H, action: Action) -> None:
        """Do ``action`` on the element. ``NotInteractableError`` if it cannot take it."""
        ...

    def screenshot(self) -> bytes | None:
        """PNG bytes of the screen, or ``None`` without ``Capability.SCREENSHOT``."""
        ...

    def context(self) -> ScreenContext:
        """The application and screen currently shown."""
        ...
