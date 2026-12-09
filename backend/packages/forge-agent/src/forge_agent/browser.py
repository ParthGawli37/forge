"""The browser driver: a real, visible browser through Playwright.

Browsers: the bundled Chromium, Firefox and WebKit, or the Chrome and Edge already installed on
the tester's computer (``chrome``, ``msedge``), which need no download.

Each run gets a fresh, throwaway browser profile: the tester's own logins and cookies are never
used or touched. Downloads are refused and only http(s) pages can be opened.

Finding elements is explainable and refuses to guess: a target such as ``"Sign in"`` is tried
as a button, a link, a field label, a placeholder, visible text and a test id, in that order.
The first strategy with exactly one visible match wins and the report says which one it was.
If a strategy finds several matches, the step fails and lists them, instead of clicking the
first one and hoping.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from pathlib import Path
from typing import Literal

from playwright.sync_api import (
    Browser,
    BrowserContext,
    ConsoleMessage,
    ElementHandle,
    Error,
    Locator,
    Page,
    Playwright,
    Request,
    Response,
    sync_playwright,
)
from playwright.sync_api import TimeoutError as PlaywrightTimeout

from forge_agent.driver import Outcome, PageEvidence, StepFailed
from forge_agent.steps import Action, Step, check_url

BrowserName = Literal["chromium", "chrome", "msedge", "firefox", "webkit"]
BROWSERS: tuple[BrowserName, ...] = ("chromium", "chrome", "msedge", "firefox", "webkit")
_SWIPE_SCROLL = {"up": (0, 600), "down": (0, -600), "left": (600, 0), "right": (-600, 0)}
_EVIDENCE_LIMIT = 50  # keep reports readable on a noisy page

Strategy = tuple[str, Callable[[Page, str], Locator]]

# Roles that "click" can mean, tried by accessible name before anything looser.
_CLICK_STRATEGIES: list[Strategy] = [
    ("button named", lambda p, t: p.get_by_role("button", name=t, exact=True)),
    ("link named", lambda p, t: p.get_by_role("link", name=t, exact=True)),
    ("tab named", lambda p, t: p.get_by_role("tab", name=t, exact=True)),
    ("menu item named", lambda p, t: p.get_by_role("menuitem", name=t, exact=True)),
    ("checkbox named", lambda p, t: p.get_by_role("checkbox", name=t, exact=True)),
    ("radio named", lambda p, t: p.get_by_role("radio", name=t, exact=True)),
    ("label", lambda p, t: p.get_by_label(t, exact=True)),
    ("exact text", lambda p, t: p.get_by_text(t, exact=True)),
    ("test id", lambda p, t: p.get_by_test_id(t)),
    ("button containing", lambda p, t: p.get_by_role("button", name=t)),
    ("link containing", lambda p, t: p.get_by_role("link", name=t)),
    ("text containing", lambda p, t: p.get_by_text(t)),
]
_FIELD_STRATEGIES: list[Strategy] = [
    ("label", lambda p, t: p.get_by_label(t, exact=True)),
    ("placeholder", lambda p, t: p.get_by_placeholder(t, exact=True)),
    ("textbox named", lambda p, t: p.get_by_role("textbox", name=t, exact=True)),
    ("combobox named", lambda p, t: p.get_by_role("combobox", name=t, exact=True)),
    ("test id", lambda p, t: p.get_by_test_id(t)),
    ("label containing", lambda p, t: p.get_by_label(t)),
    ("placeholder containing", lambda p, t: p.get_by_placeholder(t)),
]
_VISIBLE_STRATEGIES: list[Strategy] = [
    ("heading named", lambda p, t: p.get_by_role("heading", name=t, exact=True)),
    *_CLICK_STRATEGIES[:8],
    *_FIELD_STRATEGIES[1:5],
]

# Explicit prefixes for experienced testers: css=, testid=, label=, placeholder=, text=.
_PREFIXES: dict[str, Callable[[Page, str], Locator]] = {
    "css": lambda p, t: p.locator(t),
    "testid": lambda p, t: p.get_by_test_id(t),
    "label": lambda p, t: p.get_by_label(t, exact=True),
    "placeholder": lambda p, t: p.get_by_placeholder(t, exact=True),
    "text": lambda p, t: p.get_by_text(t, exact=True),
}


def _visible(locator: Locator) -> list[Locator]:
    return [loc for loc in locator.all() if loc.is_visible()]


class BrowserDriver:
    """Owns one Playwright browser for one scenario run."""

    def __init__(
        self,
        browser: BrowserName = "chromium",
        *,
        headless: bool = False,
        slow_mo_ms: int = 0,
        timeout_ms: int = 10_000,
        viewport: tuple[int, int] | None = (1280, 800),
        executable_path: str | None = None,
    ) -> None:
        if browser not in BROWSERS:
            raise ValueError(f"unknown browser {browser!r}; choose one of {', '.join(BROWSERS)}")
        self.name: str = browser
        self._timeout = timeout_ms
        self._evidence = PageEvidence()
        self._masked: list[Locator] = []
        self._pw: Playwright = sync_playwright().start()
        try:
            engine = {"firefox": self._pw.firefox, "webkit": self._pw.webkit}.get(
                browser, self._pw.chromium
            )
            channel = browser if browser in ("chrome", "msedge") else None
            self._browser: Browser = engine.launch(
                headless=headless,
                slow_mo=slow_mo_ms,
                channel=channel,
                executable_path=executable_path,
            )
            self._context: BrowserContext = self._browser.new_context(
                viewport={"width": viewport[0], "height": viewport[1]} if viewport else None,
                accept_downloads=False,
            )
            self._context.set_default_timeout(timeout_ms)
            self.page: Page = self._context.new_page()
        except Exception:
            self._pw.stop()
            raise
        self.page.on("console", self._on_console)
        self.page.on("pageerror", lambda err: self._add(self._evidence.page_errors, str(err)))
        self.page.on("requestfailed", self._on_request_failed)
        self.page.on("response", self._on_response)

    # ---- evidence -------------------------------------------------------------------------

    @staticmethod
    def _add(bucket: list[str], text: str) -> None:
        if len(bucket) < _EVIDENCE_LIMIT:
            # Kept whole here: the runner scrubs secrets first and only then shortens it, so a
            # secret cut in half can never survive.
            bucket.append(text[:100_000])

    def _on_console(self, msg: ConsoleMessage) -> None:
        if msg.type == "error":
            self._add(self._evidence.console_errors, msg.text)

    def _on_request_failed(self, request: Request) -> None:
        self._add(
            self._evidence.failed_requests,
            f"{request.method} {_strip_query(request.url)}: {request.failure or 'failed'}",
        )

    def _on_response(self, response: Response) -> None:
        if response.status >= 400:
            self._add(
                self._evidence.failed_requests,
                f"{response.request.method} {_strip_query(response.url)}: HTTP {response.status}",
            )

    def evidence(self) -> PageEvidence:
        return self._evidence

    def reset_evidence(self) -> None:
        """Start a fresh record, for a long-lived session that runs several scenarios."""
        self._evidence = PageEvidence()

    # ---- finding elements -----------------------------------------------------------------

    def _find(self, target: str, strategies: list[Strategy]) -> tuple[Locator, str]:
        prefix, sep, rest = target.partition("=")
        if sep and prefix in _PREFIXES and rest:
            pinned = _PREFIXES[prefix]
            strategies = [(f"{prefix}=", lambda p, _t: pinned(p, rest))]
        # Elements can appear a moment after an action, so poll until the timeout.
        deadline_polls = max(1, self._timeout // 250)
        for attempt in range(deadline_polls):
            for label, make in strategies:
                matches = _visible(make(self.page, target))
                if matches:
                    return self._single(matches, target, label)
            if attempt < deadline_polls - 1:
                self.page.wait_for_timeout(250)
        raise StepFailed(f'could not find "{target}" on the page')

    @staticmethod
    def _single(matches: list[Locator], target: str, label: str) -> tuple[Locator, str]:
        if not matches:
            raise StepFailed(f'could not find "{target}" on the page')
        if len(matches) > 1:
            raise StepFailed(
                f'"{target}" matches {len(matches)} visible elements by {label}; '
                "use a more specific name or a css=/testid= target so the agent does not guess"
            )
        return matches[0], label

    # ---- steps ----------------------------------------------------------------------------

    def perform(self, step: Step, value: str | None) -> Outcome:
        try:
            return self._perform(step, value)
        except PlaywrightTimeout as exc:
            raise StepFailed(_first_line(exc)) from None
        except Error as exc:
            raise StepFailed(_first_line(exc)) from None

    def _perform(self, step: Step, value: str | None) -> Outcome:
        page = self.page
        target = step.target or ""
        match step.action:
            case Action.OPEN:
                assert value is not None  # noqa: S101 - validated when parsed
                check_url(value, step.line)
                response = page.goto(value, wait_until="domcontentloaded")
                status = response.status if response else None
                if status is not None and status >= 400:
                    raise StepFailed(f"the page answered HTTP {status}")
                return Outcome(note=f"HTTP {status}" if status else None)
            case Action.CLICK:
                loc, how = self._find(target, _CLICK_STRATEGIES)
                _pin(loc).click()
                return Outcome(found_by=how)
            case Action.FILL:
                loc, how = self._find(target, _FIELD_STRATEGIES)
                sensitive = step.hides_value or _is_password_field(loc)
                _pin(loc).fill(value or "")
                if sensitive:
                    # Whatever was typed here is blanked out of every later screenshot.
                    self._masked.append(loc)
                return Outcome(found_by=how, sensitive=sensitive)
            case Action.SELECT:
                loc, how = self._find(target, _FIELD_STRATEGIES)
                _pin(loc).select_option(label=value)
                return Outcome(found_by=how)
            case Action.CHECK | Action.UNCHECK:
                loc, how = self._find(target, _CLICK_STRATEGIES)
                _pin(loc).set_checked(step.action is Action.CHECK)
                return Outcome(found_by=how)
            case Action.PRESS:
                if step.target:
                    loc, how = self._find(target, _FIELD_STRATEGIES)
                    _pin(loc).press(value or "")
                    return Outcome(found_by=how)
                page.keyboard.press(value or "")
                return Outcome()
            case Action.EXPECT_TEXT:
                self._wait_for(
                    lambda: _page_has_text(page, value or ""), f'"{value}" never appeared'
                )
                return Outcome()
            case Action.EXPECT_NO_TEXT:
                if _page_has_text(page, value or ""):
                    raise StepFailed(f'the page shows "{value}"')
                return Outcome()
            case Action.EXPECT_VISIBLE:
                _, how = self._find(target, _VISIBLE_STRATEGIES)
                return Outcome(found_by=how)
            case Action.EXPECT_URL:
                self._wait_for(
                    lambda: (value or "") in page.url, f'the address never contained "{value}"'
                )
                return Outcome(note=_strip_query(page.url))
            case Action.EXPECT_TITLE:
                self._wait_for(
                    lambda: (value or "").lower() in page.title().lower(),
                    f'the title "{page.title()}" does not contain "{value}"',
                )
                return Outcome()
            case Action.WAIT:
                page.wait_for_timeout(float(value or 0) * 1000)
                return Outcome()
            case Action.SCREENSHOT:
                return Outcome()
            case Action.SCROLL_TO:
                loc, how = self._find(target, _VISIBLE_STRATEGIES)
                _pin(loc).scroll_into_view_if_needed()
                return Outcome(found_by=how)
            case Action.SWIPE:
                # A swipe up moves the content up, like a finger: the page scrolls down.
                dx, dy = _SWIPE_SCROLL[(value or "").lower()]
                page.mouse.wheel(dx, dy)
                return Outcome()
            case Action.LAUNCH:
                raise StepFailed("a browser cannot launch apps; run this scenario with --android")
        raise StepFailed(f"the browser cannot do {step.action.value}")  # pragma: no cover

    def _wait_for(self, check: Callable[[], bool], message: str) -> None:
        polls = max(1, self._timeout // 250)
        for attempt in range(polls):
            if check():
                return
            if attempt < polls - 1:
                self.page.wait_for_timeout(250)
        raise StepFailed(message)

    def screenshot(self, path: Path, secrets: frozenset[str] = frozenset()) -> bool:
        """Fields that received a secret are always blanked. A secret the page shows anywhere
        else (echoed text, a field it was copied into) is blanked too; if it is on screen but
        cannot be located, nothing is saved."""
        masks = [*self._masked, *self.secret_masks(secrets)]
        if secrets and masks == self._masked and self._secret_rendered(secrets):
            return False
        self.page.screenshot(path=str(path), mask=masks, mask_color="#111")
        return True

    def secret_masks(self, secrets: frozenset[str]) -> list[Locator]:
        """Locators for every visible element that renders one of ``secrets``."""
        masks: list[Locator] = []
        for secret in secrets:
            if not secret:
                continue
            text = self.page.get_by_text(secret)
            if text.count():
                masks.append(text)
            index: list[int] = self.page.evaluate(
                "(s) => [...document.querySelectorAll('input, textarea')]"
                ".map((e, i) => [e.value, e.placeholder].some((t) => (t || '').includes(s))"
                " ? i : -1)"
                ".filter((i) => i >= 0)",
                secret,
            )
            fields = self.page.locator("input, textarea")
            masks.extend(fields.nth(i) for i in index)
        return masks

    def _secret_rendered(self, secrets: frozenset[str]) -> bool:
        body = self.page.locator("body").inner_text(timeout=2000)
        return any(s and s in body for s in secrets)

    def current_location(self) -> str:
        return _strip_query(self.page.url)

    def close(self) -> None:
        try:
            self._context.close()
            self._browser.close()
        finally:
            self._pw.stop()


def _pin(loc: Locator) -> ElementHandle:
    """The exact element that passed the ambiguity check. A ``Locator`` from ``.all()`` selects
    by position and resolves again when it acts, so an element inserted before it in the
    meantime would receive the action instead; a handle cannot move."""
    handle = loc.element_handle(timeout=2000)
    if handle is None:  # pragma: no cover - element_handle raises when nothing matches
        raise StepFailed("the element disappeared before the agent could act on it")
    return handle


def _is_password_field(loc: Locator) -> bool:
    kind = (loc.get_attribute("type") or "").lower()
    complete = (loc.get_attribute("autocomplete") or "").lower()
    return kind == "password" or "password" in complete


def _page_has_text(page: Page, text: str) -> bool:
    body = page.locator("body").inner_text(timeout=2000)
    return _normalise(text) in _normalise(body)


def _normalise(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().casefold()


def _strip_query(url: str) -> str:
    """Query strings often carry tokens; reports keep only the scheme, host and path."""
    return url.split("?", 1)[0].split("#", 1)[0]


def _first_line(exc: BaseException) -> str:
    text = str(exc).strip().splitlines()
    return text[0][:300] if text else exc.__class__.__name__
