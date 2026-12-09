"""The Android driver: an app on an emulator (BlueStacks, Android Studio's emulator, any other)
or a USB phone, through an Appium server with the UiAutomator2 driver (ADR 0037).

The driver talks to the device through the small ``AndroidSession`` protocol, so it is tested
with a fake device and the real Appium client (``forge_agent.appium``) stays thin.

How a step finds its element: the driver reads the whole screen hierarchy, picks the one
visible node the target names (``forge_agent.uia``; several matches fail the step), then asks
Appium for exactly that node by its position in the hierarchy and checks that the element
Appium returns sits where the node was. If the screen changed in between, it reads it again:
it never acts on an element it has not checked.

Safety:
- The app's data is kept (``noReset``): a run never wipes the tester's app.
- Values typed into password fields, or given as ``${env:NAME}``, are secrets: a screenshot is
  withheld when a secret is readable anywhere on the screen.
- ``open`` accepts only http(s) links (sent as a deep link); there is no shell access.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from pathlib import Path
from typing import Protocol

from forge_agent.driver import Outcome, PageEvidence, StepFailed
from forge_agent.steps import Action, Step, check_url
from forge_agent.uia import (
    CLICK,
    FIELD,
    VISIBLE,
    Ambiguous,
    Node,
    Screen,
    SourceError,
    Strategy,
    find,
    normalise,
    parse_source,
)

# Android key codes for the keys a scenario can press.
KEYS = {
    "back": 4,
    "home": 3,
    "enter": 66,
    "tab": 61,
    "search": 84,
    "backspace": 67,
    "delete": 67,
    "escape": 111,
    "menu": 82,
    "space": 62,
    "app switch": 187,
}
UNSUPPORTED = {
    Action.EXPECT_URL: "an app has no address bar; check a screen with expect text instead",
    Action.EXPECT_TITLE: "an app has no page title; check a screen with expect text instead",
}
MAX_SCROLLS = 12
_POLL_SECONDS = 0.25


class AndroidSession(Protocol):
    """What the driver needs from a device. Element ids are opaque strings."""

    def source(self) -> str: ...
    def find_xpath(self, xpath: str) -> list[str]: ...
    def rect(self, element: str) -> tuple[int, int, int, int]:
        """x, y, width, height."""
        ...

    def attribute(self, element: str, name: str) -> str | None: ...
    def click(self, element: str) -> None: ...
    def clear(self, element: str) -> None: ...
    def type_text(self, element: str, text: str) -> None: ...
    def press_key(self, keycode: int) -> None: ...
    def swipe(self, direction: str, area: tuple[int, int, int, int]) -> None:
        """Move the content in ``direction`` (a finger swipe) inside left, top, right, bottom."""
        ...

    def launch(self, package: str, activity: str | None) -> None: ...
    def deep_link(self, url: str) -> None: ...
    def screenshot_png(self) -> bytes: ...
    def current_app(self) -> str: ...
    def crash_log(self) -> list[str]: ...
    def close(self) -> None: ...


class AndroidDriver:
    """Runs steps on one Android device session."""

    def __init__(
        self,
        session: AndroidSession,
        *,
        device: str = "",
        timeout_s: float = 10,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.session = session
        self.name = f"android:{device}" if device else "android"
        self._timeout = max(0.0, timeout_s)
        self._sleep = sleep
        self._clock = clock

    # ---- reading the screen ---------------------------------------------------------------

    def screen(self) -> Screen:
        try:
            return parse_source(self.session.source())
        except SourceError as exc:
            raise StepFailed(str(exc)) from None

    def _deadline(self) -> float:
        return self._clock() + self._timeout

    def _find(self, target: str, strategies: list[Strategy]) -> tuple[Screen, Node, str]:
        deadline = self._deadline()  # elapsed time, however long each screen read takes
        while True:
            screen = self.screen()
            try:
                found = find(screen, target, strategies)
            except Ambiguous as many:
                names = ", ".join(n.label() for n in many.matches[:5])
                raise StepFailed(
                    f'"{target}" matches {len(many.matches)} visible elements by {many.label} '
                    f"({names}); use a more specific name or an id=/desc= target so the agent "
                    "does not guess"
                ) from None
            if found is not None:
                node, how = found
                return screen, node, how
            if self._clock() >= deadline:
                raise StepFailed(f'could not find "{target}" on the screen')
            self._sleep(min(_POLL_SECONDS, deadline - self._clock()))

    def _element(self, node: Node) -> str:
        """Appium's handle for exactly this node, checked by identity and position: an element
        that was replaced (a list refresh puts "Bill 24" where "Bill 20" was) or moved since
        the screen was read is not acted on; the screen is read again instead."""
        ids = self.session.find_xpath(node.xpath)
        if len(ids) != 1:
            raise _Moved
        for name, expected in (
            ("class", node.cls),
            ("resource-id", node.resource_id),
            ("content-desc", node.desc),
            ("text", node.text),
        ):
            value = self.session.attribute(ids[0], name) or ""
            if (
                name == "content-desc" and value == "null" and not expected
            ):  # UiAutomator2: no label
                value = ""
            if value != expected:
                raise _Moved
        x, y, width, height = self.session.rect(ids[0])
        left, top, right, bottom = node.bounds
        if abs(x - left) > 1 or abs(y - top) > 1 or abs(x + width - right) > 1:
            raise _Moved
        if abs(y + height - bottom) > 1:
            raise _Moved
        return ids[0]

    def _act(
        self,
        target: str,
        strategies: list[Strategy],
        pick: Callable[[Screen, Node], Node | None],
        act: Callable[[Screen, Node, str], Outcome],
    ) -> Outcome:
        """Find, resolve and act, reading the screen again (until the timeout) when it moved
        between reading and acting."""
        deadline = self._clock() + max(self._timeout, _POLL_SECONDS)
        while True:
            screen, node, how = self._find(target, strategies)
            chosen = pick(screen, node)
            if chosen is None:
                raise StepFailed(f'"{target}" is not something that can be done that way')
            try:
                return act(screen, chosen, how)
            except _Moved:
                if self._clock() >= deadline:
                    raise StepFailed(
                        f'"{target}" kept changing on the screen; the step was not carried out'
                    ) from None
                self._sleep(_POLL_SECONDS)

    def _wait_for(self, check: Callable[[Screen], bool], message: str) -> None:
        deadline = self._deadline()
        while not check(self.screen()):
            if self._clock() >= deadline:
                raise StepFailed(message)
            self._sleep(min(_POLL_SECONDS, deadline - self._clock()))

    # ---- steps ----------------------------------------------------------------------------

    def perform(self, step: Step, value: str | None) -> Outcome:
        if step.action in UNSUPPORTED:
            raise StepFailed(UNSUPPORTED[step.action])
        target = step.target or ""
        match step.action:
            case Action.LAUNCH:
                package, _, activity = (value or "").partition("/")
                self.session.launch(package, activity or None)
                return Outcome(note=package)
            case Action.OPEN:
                check_url(value or "", step.line)
                self.session.deep_link(value or "")
                return Outcome()
            case Action.CLICK:
                return self._act(target, CLICK, Screen.clickable_for, self._click)
            case Action.FILL:
                return self._act(target, FIELD, _same, self._fill(step, value or ""))
            case Action.SELECT:
                return self._select(target, value or "")
            case Action.CHECK | Action.UNCHECK:
                return self._act(target, CLICK, Screen.checkable_for, self._check(step.action))
            case Action.PRESS:
                return self._press(step, value or "")
            case Action.EXPECT_TEXT:
                self._wait_for(lambda s: s.shows(value or ""), f'"{value}" never appeared')
                return Outcome()
            case Action.EXPECT_NO_TEXT:
                if self.screen().shows(value or ""):
                    raise StepFailed(f'the screen shows "{value}"')
                return Outcome()
            case Action.EXPECT_VISIBLE:
                _, _, how = self._find(target, VISIBLE)
                return Outcome(found_by=how)
            case Action.SWIPE:
                self.session.swipe((value or "").lower(), self._swipe_area(self.screen()))
                return Outcome()
            case Action.SCROLL_TO:
                return self._scroll_to(target)
            case Action.WAIT:
                self._sleep(float(value or 0))
                return Outcome()
            case Action.SCREENSHOT:
                return Outcome()
        raise StepFailed(f"Android cannot do {step.action.value}")

    def _click(self, _screen: Screen, node: Node, how: str) -> Outcome:
        if not node.enabled:
            raise StepFailed(f"{node.label()} is disabled")
        self.session.click(self._element(node))
        return Outcome(found_by=how)

    def _fill(self, step: Step, value: str) -> Callable[[Screen, Node, str], Outcome]:
        def fill(_screen: Screen, node: Node, how: str) -> Outcome:
            element = self._element(node)
            sensitive = step.hides_value or node.password
            try:
                self.session.click(element)
                self.session.clear(element)
                self.session.type_text(element, value)
            except Exception as exc:  # the value may have arrived although the call failed
                if sensitive:
                    raise StepFailed(
                        f"typing into {node.label()} failed: {exc}", sensitive=True
                    ) from None
                raise
            return Outcome(found_by=how, sensitive=sensitive)

        return fill

    def _check(self, action: Action) -> Callable[[Screen, Node, str], Outcome]:
        wanted = action is Action.CHECK

        def check(_screen: Screen, node: Node, how: str) -> Outcome:
            if node.checked == wanted:
                return Outcome(found_by=how, note="already " + ("on" if wanted else "off"))
            self.session.click(self._element(node))
            self._wait_for(
                lambda s: _checked_at(s, node) == wanted,
                f"{node.label()} did not turn {'on' if wanted else 'off'}",
            )
            return Outcome(found_by=how)

        return check

    def _select(self, target: str, option: str) -> Outcome:
        """A spinner or dropdown: open it, then tap the one option with that exact text."""
        opened = self._act(target, CLICK, Screen.clickable_for, self._click)
        exact: list[Strategy] = [CLICK[0], CLICK[1]]
        self._act(option, exact, Screen.clickable_for, self._click)
        return opened

    def _press(self, step: Step, key: str) -> Outcome:
        code = KEYS.get(normalise(key))
        if code is None:
            raise StepFailed(f'Android has no key "{key}"; use one of: {", ".join(KEYS)}')
        outcome = Outcome()
        if step.target:
            outcome = self._act(step.target, FIELD, _same, self._focus)
        self.session.press_key(code)
        return outcome

    def _focus(self, _screen: Screen, node: Node, how: str) -> Outcome:
        """A key goes to whatever has focus, so tap the field and confirm it has focus."""
        element = self._element(node)
        self.session.click(element)
        if self.session.attribute(element, "focused") != "true":
            raise StepFailed(f"{node.label()} did not take focus, so the key was not pressed")
        return Outcome(found_by=how)

    def _scroll_to(self, target: str) -> Outcome:
        """Swipe until the target is on screen; stop when the screen no longer changes."""
        before = ""
        for _ in range(MAX_SCROLLS + 1):
            source = self.session.source()
            try:
                screen = parse_source(source)
                found = find(screen, target, VISIBLE)
            except SourceError as exc:
                raise StepFailed(str(exc)) from None
            except Ambiguous as many:
                raise StepFailed(
                    f'"{target}" matches {len(many.matches)} visible elements by {many.label}'
                ) from None
            if found is not None:
                return Outcome(found_by=found[1])
            if source == before:
                break  # the end of the list
            before = source
            self.session.swipe("up", self._swipe_area(screen))
            self._sleep(_POLL_SECONDS)
        raise StepFailed(f'scrolled to the end and "{target}" never appeared')

    @staticmethod
    def _swipe_area(screen: Screen) -> tuple[int, int, int, int]:
        """The largest scrollable area, else the whole screen."""
        scrollable = [n for n in screen.visible() if n.scrollable]
        if scrollable:
            return max(scrollable, key=lambda n: n.area).bounds
        return screen.size

    # ---- reporting ------------------------------------------------------------------------

    def screenshot(self, path: Path, secrets: frozenset[str] = frozenset()) -> bool:
        """Android cannot black out part of the screen reliably, so a screenshot is withheld
        whenever a secret is readable on screen: in any one element, or spread over several
        (one digit per box). The screen is checked before and after the capture, so a secret
        that appears while the picture is taken withholds it too. Password fields show dots."""
        if secrets and self._shows_secret(secrets):
            return False
        png = self.session.screenshot_png()
        if secrets and self._shows_secret(secrets):
            return False
        path.write_bytes(png)
        return True

    def _shows_secret(self, secrets: frozenset[str]) -> bool:
        texts = [t for n in self.screen().visible() for t in (n.text, n.desc, n.hint) if t]
        joined = "".join(texts)
        squashed = "".join(joined.split())
        for secret in secrets:
            if not secret:
                continue
            compact = "".join(secret.split())
            if any(secret in t for t in texts) or secret in joined:
                return True
            if compact and compact in squashed:
                return True
        return False

    def current_location(self) -> str:
        return self.session.current_app()

    def evidence(self) -> PageEvidence:
        try:
            crashes = self.session.crash_log()
        except Exception:  # a device without logcat access still has a result
            crashes = []
        return PageEvidence(page_errors=crashes[:50])

    def close(self) -> None:
        self.session.close()


class _Moved(Exception):
    """The node read from the hierarchy is no longer where it was."""


def _same(_screen: Screen, node: Node) -> Node:
    return node


def _checked_at(screen: Screen, node: Node) -> bool | None:
    for candidate in screen.nodes:
        same = (candidate.xpath, candidate.cls, candidate.resource_id, candidate.desc)
        if same == (node.xpath, node.cls, node.resource_id, node.desc):
            return candidate.checked
    return None
