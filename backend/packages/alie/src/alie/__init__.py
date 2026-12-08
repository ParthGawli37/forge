"""ALIE: Adaptive Locator Intelligence Engine.

Finds UI elements again when a test's locator stops working, explains how sure it is,
validates the replacement and refuses when it is not safe. Framework-independent and usable
with no AI provider. Design: docs/design/alie.md; decision record: ADR 0034.

The public core API (stable within a minor version):

- ``alie.model``: ``ElementSnapshot``, ``ElementSummary``, ``Bounds``, ``ScreenContext``
- ``alie.kinds``: ``Platform``, ``ElementKind`` and the per-platform kind mappings
- ``alie.locators``: ``Locator``, ``Strategy``
- ``alie.adapter``: the ``AutomationAdapter`` contract, actions and errors
"""

from alie.adapter import (
    Action,
    ActionKind,
    AdapterError,
    AdapterUnavailableError,
    AutomationAdapter,
    Candidate,
    Capability,
    ElementState,
    InvalidLocatorError,
    NotInteractableError,
    StaleElementError,
    UnsupportedActionError,
    UnsupportedLocatorError,
)
from alie.kinds import ElementKind, Platform
from alie.locators import Locator, LocatorFormatError, Strategy
from alie.model import (
    Bounds,
    ElementSnapshot,
    ElementSummary,
    ScreenContext,
    SnapshotFormatError,
)

__version__ = "0.0.1"

__all__ = [
    "Action",
    "ActionKind",
    "AdapterError",
    "AdapterUnavailableError",
    "AutomationAdapter",
    "Bounds",
    "Candidate",
    "Capability",
    "ElementKind",
    "ElementSnapshot",
    "ElementState",
    "ElementSummary",
    "InvalidLocatorError",
    "Locator",
    "LocatorFormatError",
    "NotInteractableError",
    "Platform",
    "ScreenContext",
    "SnapshotFormatError",
    "StaleElementError",
    "Strategy",
    "UnsupportedActionError",
    "UnsupportedLocatorError",
    "__version__",
]
