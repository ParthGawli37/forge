"""The adapter contract suite: behaviour every ``AutomationAdapter`` must show.

A new adapter proves it fits the core by passing these tests against a fixture screen that
contains the elements described by ``ContractPage``. Usage with pytest::

    class TestSeleniumContract(AdapterContract):
        @pytest.fixture
        def adapter(self): ...      # an adapter showing the contract screen
        @pytest.fixture
        def page(self): ...         # the ContractPage with this platform's locators

The suite uses plain ``assert`` and does not import pytest, so the library stays
dependency-free. ``contract_screen()`` builds the reference screen for the fake adapter; the
Selenium adapter's fixture is the same page as HTML (AL3).
"""

from __future__ import annotations

import json
import struct
import zlib
from dataclasses import dataclass
from typing import Any

from alie.adapter import (
    Action,
    ActionKind,
    AdapterError,
    AutomationAdapter,
    Capability,
    InvalidLocatorError,
    NotInteractableError,
    UnsupportedLocatorError,
)
from alie.kinds import ElementKind
from alie.locators import Locator, Strategy
from alie.model import ElementSnapshot, ScreenContext
from alie.testing.fake import FakeScreen, el

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


@dataclass(frozen=True)
class ContractPage:
    """Locators for the logical elements of the contract screen on one platform.

    - ``save``: one visible, enabled button whose name contains ``save_text``.
    - ``hidden``: present but not visible. ``disabled``: visible, not enabled.
    - ``duplicate``: matches exactly two buttons. ``text_input``: a text field.
    - ``missing``: matches nothing. ``unsupported``: a strategy this platform lacks.
    - ``malformed``: a syntax error the framework rejects, or ``None`` if not expressible.
    """

    save: Locator
    hidden: Locator
    disabled: Locator
    duplicate: Locator
    text_input: Locator
    missing: Locator
    unsupported: Locator
    malformed: Locator | None
    save_text: str = "Save"


WEB_CONTRACT_PAGE = ContractPage(
    save=Locator(Strategy.ID, "save"),
    hidden=Locator(Strategy.ID, "advanced"),
    disabled=Locator(Strategy.ID, "reset"),
    duplicate=Locator(Strategy.CLASS_NAME, "row-delete"),
    text_input=Locator(Strategy.NAME, "email"),
    missing=Locator(Strategy.ID, "does-not-exist"),
    unsupported=Locator(Strategy.ACCESSIBILITY_ID, "save"),
    malformed=Locator(Strategy.XPATH, "//button[@id='save'"),
)

CONTRACT_URL = "http://alie.test/contract"


def contract_screen() -> FakeScreen:
    """The web contract screen as fake nodes (mirrors the HTML fixture used by AL3)."""
    return FakeScreen.web(
        CONTRACT_URL,
        el(
            "html",
            el(
                "body",
                el("header", el("h1", text="Account settings")),
                el(
                    "form",
                    el("label", text="Email"),
                    el(
                        "input",
                        id="email",
                        name="email",
                        label="Email",
                        attributes={"type": "email"},
                    ),
                    el("button", text="Save", id="save", test_id="save-button", classes="btn"),
                    el("button", text="Reset", id="reset", enabled=False),
                    el("button", text="Advanced", id="advanced", visible=False),
                    id="profile",
                ),
                el(
                    "ul",
                    el("li", el("button", text="Delete", classes="row-delete")),
                    el("li", el("button", text="Delete", classes="row-delete")),
                ),
            ),
        ),
        title="ALIE contract",
    )


class AdapterContract:
    """Subclass with ``adapter`` and ``page`` fixtures. See the module docstring."""

    def test_finds_a_unique_element(
        self, adapter: AutomationAdapter[Any], page: ContractPage
    ) -> None:
        assert len(adapter.find_all(page.save)) == 1

    def test_nothing_found_is_empty_not_an_error(
        self, adapter: AutomationAdapter[Any], page: ContractPage
    ) -> None:
        assert list(adapter.find_all(page.missing)) == []

    def test_finds_every_duplicate(
        self, adapter: AutomationAdapter[Any], page: ContractPage
    ) -> None:
        assert len(adapter.find_all(page.duplicate)) == 2

    def test_refuses_strategies_the_platform_lacks(
        self, adapter: AutomationAdapter[Any], page: ContractPage
    ) -> None:
        assert not page.unsupported.supported_on(adapter.platform)
        try:
            adapter.find_all(page.unsupported)
        except UnsupportedLocatorError as exc:
            assert exc.adapter == adapter.name
        else:
            raise AssertionError("an unsupported strategy must raise UnsupportedLocatorError")

    def test_reports_malformed_locators(
        self, adapter: AutomationAdapter[Any], page: ContractPage
    ) -> None:
        if page.malformed is None:
            return
        try:
            adapter.find_all(page.malformed)
        except InvalidLocatorError:
            pass
        else:
            raise AssertionError("a malformed locator must raise InvalidLocatorError")

    def test_snapshot_is_normalized_and_serializable(
        self, adapter: AutomationAdapter[Any], page: ContractPage
    ) -> None:
        (handle,) = adapter.find_all(page.save)
        snap = adapter.snapshot(handle)
        assert snap.platform is adapter.platform
        assert snap.kind is ElementKind.BUTTON
        assert snap.best_name is not None and page.save_text in snap.best_name
        assert snap.visible and snap.enabled
        assert snap.ancestors, "a snapshot carries its ancestors for context"
        assert snap.path, "a snapshot records where the element was"
        stored = json.loads(json.dumps(snap.to_dict()))
        assert ElementSnapshot.from_dict(stored) == snap

    def test_snapshot_never_holds_typed_values(
        self, adapter: AutomationAdapter[Any], page: ContractPage
    ) -> None:
        (field_handle,) = adapter.find_all(page.text_input)
        adapter.perform(field_handle, Action(ActionKind.TYPE_TEXT, "secret-value-123"))
        snap = adapter.snapshot(field_handle)
        assert snap.kind is ElementKind.TEXT_INPUT
        assert "secret-value-123" not in json.dumps(snap.to_dict())

    def test_state_reports_hidden_and_disabled(
        self, adapter: AutomationAdapter[Any], page: ContractPage
    ) -> None:
        (hidden,) = adapter.find_all(page.hidden)
        (disabled,) = adapter.find_all(page.disabled)
        assert adapter.state(hidden).visible is False
        assert adapter.snapshot(hidden).visible is False
        disabled_state = adapter.state(disabled)
        assert disabled_state.visible is True
        assert disabled_state.enabled is False
        assert not disabled_state.interactable

    def test_inspect_lists_candidates(
        self, adapter: AutomationAdapter[Any], page: ContractPage
    ) -> None:
        if Capability.INSPECT not in adapter.capabilities:
            return
        (handle,) = adapter.find_all(page.save)
        save = adapter.snapshot(handle)
        buttons = adapter.inspect(kinds=frozenset({ElementKind.BUTTON}))
        assert all(c.snapshot.kind is ElementKind.BUTTON for c in buttons)
        assert any(c.snapshot.path == save.path for c in buttons)
        # Hidden elements are listed: validation, not inspection, decides what is usable.
        assert any(not c.snapshot.visible for c in buttons)
        assert len(adapter.inspect(limit=2)) == 2

    def test_performs_actions_and_refuses_disabled(
        self, adapter: AutomationAdapter[Any], page: ContractPage
    ) -> None:
        (save,) = adapter.find_all(page.save)
        adapter.perform(save, Action(ActionKind.CLICK))
        (disabled,) = adapter.find_all(page.disabled)
        try:
            adapter.perform(disabled, Action(ActionKind.CLICK))
        except NotInteractableError:
            pass
        else:
            raise AssertionError("clicking a disabled element must raise NotInteractableError")

    def test_context_names_the_screen(
        self, adapter: AutomationAdapter[Any], page: ContractPage
    ) -> None:
        context = adapter.context()
        assert isinstance(context, ScreenContext)
        assert context.platform is adapter.platform
        assert ScreenContext.from_dict(context.to_dict()) == context

    def test_screenshot_matches_capability(
        self, adapter: AutomationAdapter[Any], page: ContractPage
    ) -> None:
        shot = adapter.screenshot()
        if Capability.SCREENSHOT in adapter.capabilities:
            assert shot is not None and shot.startswith(PNG_SIGNATURE)
            _assert_decodable_png(shot)
        else:
            assert shot is None

    def test_errors_are_adapter_errors(
        self, adapter: AutomationAdapter[Any], page: ContractPage
    ) -> None:
        for locator in (page.unsupported, page.malformed):
            if locator is None:
                continue
            try:
                adapter.find_all(locator)
            except AdapterError:
                continue
            raise AssertionError(f"{locator} should have raised an AdapterError")


def _assert_decodable_png(data: bytes) -> None:
    """Walk the PNG chunks: every checksum is right, IHDR comes first, IEND last, and the
    image data inflates. Enough to catch a corrupt screenshot without an image library."""
    pos, kinds, idat = len(PNG_SIGNATURE), [], b""
    while pos < len(data):
        (length,) = struct.unpack(">I", data[pos : pos + 4])
        kind, body = data[pos + 4 : pos + 8], data[pos + 8 : pos + 8 + length]
        (crc,) = struct.unpack(">I", data[pos + 8 + length : pos + 12 + length])
        assert zlib.crc32(kind + body) == crc, f"bad checksum in PNG chunk {kind!r}"
        kinds.append(kind)
        if kind == b"IDAT":
            idat += body
        pos += 12 + length
    assert kinds[0] == b"IHDR" and kinds[-1] == b"IEND", "PNG chunks out of order"
    zlib.decompress(idat)
