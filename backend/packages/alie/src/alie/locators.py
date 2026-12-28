"""Locators: how a test asks for an element, in a framework-neutral form.

A ``Locator`` is a strategy plus a value, such as ``css=button.pay`` or
``accessibility_id=checkout_pay``. Strategies use one vocabulary for every framework; each
adapter translates them (Selenium ``By.CSS_SELECTOR``, Appium ``AppiumBy.ACCESSIBILITY_ID``,
Playwright ``page.get_by_test_id``). Not every strategy exists on every platform:
``supported_on`` says which, so the core never proposes a CSS selector for an Android app.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from alie.kinds import ElementKind, Platform

MAX_LOCATOR_VALUE = 2000


class LocatorFormatError(ValueError):
    """A locator string or stored locator cannot be understood."""


class Strategy(StrEnum):
    ID = "id"
    NAME = "name"
    CSS = "css"
    XPATH = "xpath"
    CLASS_NAME = "class_name"
    TAG_NAME = "tag_name"
    LINK_TEXT = "link_text"
    PARTIAL_LINK_TEXT = "partial_link_text"
    #: The attribute meant for tests (``data-testid`` on the web by default).
    TEST_ID = "test_id"
    #: Mobile and desktop accessibility identifier (content-desc, accessibilityIdentifier,
    #: AutomationId).
    ACCESSIBILITY_ID = "accessibility_id"
    #: Kind plus accessible name, written ``role=button|Pay now`` (name optional).
    ROLE = "role"
    #: Exact visible text after whitespace normalization.
    TEXT = "text"
    ANDROID_UIAUTOMATOR = "android_uiautomator"
    IOS_PREDICATE = "ios_predicate"
    IOS_CLASS_CHAIN = "ios_class_chain"


_COMMON = frozenset({Strategy.XPATH, Strategy.CLASS_NAME, Strategy.TEXT, Strategy.ROLE})

PLATFORM_STRATEGIES: Mapping[Platform, frozenset[Strategy]] = {
    Platform.WEB: _COMMON
    | {
        Strategy.ID,
        Strategy.NAME,
        Strategy.CSS,
        Strategy.TAG_NAME,
        Strategy.LINK_TEXT,
        Strategy.PARTIAL_LINK_TEXT,
        Strategy.TEST_ID,
    },
    Platform.ANDROID: _COMMON
    | {Strategy.ID, Strategy.ACCESSIBILITY_ID, Strategy.ANDROID_UIAUTOMATOR},
    Platform.IOS: _COMMON
    | {Strategy.ID, Strategy.ACCESSIBILITY_ID, Strategy.IOS_PREDICATE, Strategy.IOS_CLASS_CHAIN},
    Platform.DESKTOP: _COMMON | {Strategy.ID, Strategy.NAME, Strategy.ACCESSIBILITY_ID},
}


@dataclass(frozen=True, slots=True)
class Locator:
    strategy: Strategy
    value: str

    def __post_init__(self) -> None:
        if not isinstance(self.strategy, Strategy):
            raise LocatorFormatError(f"unknown strategy: {self.strategy!r}")
        if not self.value or not self.value.strip():
            raise LocatorFormatError("a locator needs a value")
        if len(self.value) > MAX_LOCATOR_VALUE:
            raise LocatorFormatError(f"locator values are limited to {MAX_LOCATOR_VALUE} chars")
        if self.strategy is Strategy.ROLE:
            role = self.value.split("|", 1)[0].strip()
            try:
                ElementKind(role)
            except ValueError as exc:
                raise LocatorFormatError(f"unknown role in locator: {role!r}") from exc

    @classmethod
    def role(cls, kind: ElementKind, name: str | None = None) -> Locator:
        return cls(Strategy.ROLE, f"{kind.value}|{name}" if name else kind.value)

    @property
    def role_parts(self) -> tuple[ElementKind, str | None]:
        """For ``role`` locators: the kind and the optional accessible name."""
        if self.strategy is not Strategy.ROLE:
            raise LocatorFormatError("role_parts is only defined for role locators")
        kind, _, name = self.value.partition("|")
        return ElementKind(kind.strip()), (name.strip() or None)

    def supported_on(self, platform: Platform) -> bool:
        return self.strategy in PLATFORM_STRATEGIES[platform]

    def __str__(self) -> str:
        return f"{self.strategy.value}={self.value}"

    @classmethod
    def parse(cls, text: str) -> Locator:
        """Parse ``strategy=value`` (the form ``str()`` produces). The value may contain ``=``."""
        strategy, sep, value = text.partition("=")
        if not sep:
            raise LocatorFormatError("write a locator as strategy=value, e.g. css=button.pay")
        try:
            return cls(Strategy(strategy.strip().lower()), value)
        except ValueError as exc:
            if isinstance(exc, LocatorFormatError):
                raise
            raise LocatorFormatError(f"unknown strategy: {strategy.strip()!r}") from exc

    def to_dict(self) -> dict[str, str]:
        return {"strategy": self.strategy.value, "value": self.value}

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Locator:
        strategy, value = data.get("strategy"), data.get("value")
        if not isinstance(strategy, str) or not isinstance(value, str):
            raise LocatorFormatError("a stored locator needs strategy and value strings")
        try:
            return cls(Strategy(strategy.strip().lower()), value)
        except ValueError as exc:
            if isinstance(exc, LocatorFormatError):
                raise
            raise LocatorFormatError(f"unknown strategy: {strategy!r}") from exc
