"""A small client for an Appium server (W3C WebDriver plus Appium's ``mobile:`` commands).

Written on the standard library instead of the Appium Python client, which pulls in Selenium:
the agent needs about fifteen commands, and a plain HTTP client is easy to read and to test
against a fake server (ADR 0037).

Appium runs on the tester's computer (``appium`` from npm, with the ``uiautomator2`` driver)
and talks to the device over ADB. The default address is Appium 2's ``http://127.0.0.1:4723``.
"""

from __future__ import annotations

import base64
import binascii
import json
import re
import sys
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any
from urllib.parse import quote, urlsplit

DEFAULT_SERVER = "http://127.0.0.1:4723"
_ELEMENT = "element-6066-11e4-a52e-4f735466cecf"
_CRASH = re.compile(r"FATAL EXCEPTION|ANR in |AndroidRuntime|has died|Force finishing", re.I)
_MAX_RESPONSE = 32 * 1024 * 1024


class AppiumError(RuntimeError):
    """Appium answered with an error, or could not be reached. ``code`` is the W3C error
    code when Appium sent one (``invalid session id``, ``no such element``...)."""

    def __init__(self, message: str, code: str = "") -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True, slots=True)
class Target:
    """What to start: a device and, optionally, an app."""

    device: str | None = None  # adb serial, e.g. 127.0.0.1:5555 for BlueStacks
    app: str | None = None  # com.example.app or com.example.app/.MainActivity
    apk: str | None = None  # path to an .apk to install first


def check_server(url: str) -> str:
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.netloc:
        raise AppiumError(f"the Appium address must be http(s)://host:port, not {url!r}")
    return url.rstrip("/")


def capabilities(target: Target) -> dict[str, Any]:
    caps: dict[str, Any] = {
        "platformName": "Android",
        "appium:automationName": "UiAutomator2",
        "appium:noReset": True,  # never wipe the tester's app data
        "appium:newCommandTimeout": 300,
    }
    if target.device:
        caps["appium:udid"] = target.device
    if target.app:
        package, _, activity = target.app.partition("/")
        caps["appium:appPackage"] = package
        if activity:
            caps["appium:appActivity"] = activity
    if target.apk:
        caps["appium:app"] = target.apk
    return caps


def _request(url: str, method: str, body: dict[str, Any] | None, timeout: float) -> dict[str, Any]:
    data = None if body is None else json.dumps(body).encode()
    request = urllib.request.Request(  # noqa: S310 - scheme checked by check_server
        url, data=data, method=method, headers={"Content-Type": "application/json"}
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310
            raw = response.read(_MAX_RESPONSE + 1)
    except urllib.error.HTTPError as exc:
        raw = exc.read(_MAX_RESPONSE + 1)
        message, code = _message(raw)
        raise AppiumError(message or f"Appium answered HTTP {exc.code}", code) from None
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        reason = getattr(exc, "reason", exc)
        raise AppiumError(f"cannot reach Appium at {url.split('/session')[0]}: {reason}") from None
    if len(raw) > _MAX_RESPONSE:
        raise AppiumError("Appium's answer was too large")
    try:
        parsed = json.loads(raw or b"{}")
    except json.JSONDecodeError:
        raise AppiumError("Appium's answer was not JSON") from None
    if not isinstance(parsed, dict):
        raise AppiumError("Appium's answer was not a JSON object")
    return parsed


def _message(raw: bytes) -> tuple[str, str]:
    """The error message and W3C code. The message is kept whole (up to 20,000 characters):
    the runner removes secrets first, then shortens it for display."""
    try:
        value = json.loads(raw).get("value", {})
    except (json.JSONDecodeError, AttributeError):
        return "", ""
    if not isinstance(value, dict):
        return "", ""
    code = str(value.get("error") or "")
    message = str(value.get("message") or code)
    if len(message) > 20_000:  # dropped, never cut: a cut could split a secret past scrubbing
        message = f"Appium error {code or '(no code)'}; the message was too long to show"
    return message, code


def server_status(server: str, timeout: float = 5) -> dict[str, Any]:
    """Appium's ``/status``: raises ``AppiumError`` when it is not running."""
    value = _request(check_server(server) + "/status", "GET", None, timeout).get("value")
    return value if isinstance(value, dict) else {}


_NO_LAUNCHER = ("launchable activity", "no activity found", "cannot be launched")


def _launcher_hint(exc: AppiumError, app: str | None) -> AppiumError:
    """Some apps have no launcher entry (BlueStacks hides Settings), so Appium can't find the
    activity to start: say how to name it instead of passing the raw error on."""
    text = str(exc).lower()
    if not app or "/" in app or not any(hint in text for hint in _NO_LAUNCHER):
        return exc
    return AppiumError(
        f"{app} has no launcher entry on this device, so give the screen to open as "
        "package/activity, for example com.android.settings/.Settings. "
        f"Appium said: {exc}",
        exc.code,
    )


class AppiumSession:
    """One Appium session; implements ``forge_agent.android.AndroidSession``."""

    def __init__(
        self,
        server: str = DEFAULT_SERVER,
        target: Target | None = None,
        *,
        timeout: float = 60,
        start_timeout: float = 240,  # the first session installs UiAutomator2 on the device
    ) -> None:
        self._server = check_server(server)
        self._timeout = timeout
        body = {
            "capabilities": {"alwaysMatch": capabilities(target or Target()), "firstMatch": [{}]}
        }
        try:
            answer = _request(self._server + "/session", "POST", body, start_timeout)
        except AppiumError as exc:
            raise _launcher_hint(exc, (target or Target()).app) from None
        value = answer.get("value")
        session_id = value.get("sessionId") if isinstance(value, dict) else None
        session_id = session_id or answer.get("sessionId")
        if not isinstance(session_id, str) or not session_id:
            raise AppiumError("Appium did not start a session")
        self.id = session_id
        self._base = f"{self._server}/session/{quote(session_id, safe='')}"

    def _call(self, method: str, path: str, body: dict[str, Any] | None = None) -> Any:
        if method == "POST" and body is None:
            body = {}
        return _request(self._base + path, method, body, self._timeout).get("value")

    def _mobile(self, command: str, args: dict[str, Any] | None = None) -> Any:
        return self._call(
            "POST", "/execute/sync", {"script": f"mobile: {command}", "args": [args or {}]}
        )

    @staticmethod
    def _el(element: str) -> str:
        return "/element/" + quote(element, safe="")

    # ---- AndroidSession -------------------------------------------------------------------

    def source(self) -> str:
        value = self._call("GET", "/source")
        if not isinstance(value, str):
            raise AppiumError("Appium returned no screen hierarchy")
        return value

    def find_xpath(self, xpath: str) -> list[str]:
        value = self._call("POST", "/elements", {"using": "xpath", "value": xpath})
        if not isinstance(value, list):
            return []
        return [str(e[_ELEMENT]) for e in value if isinstance(e, dict) and _ELEMENT in e]

    def rect(self, element: str) -> tuple[int, int, int, int]:
        value = self._call("GET", self._el(element) + "/rect")
        if not isinstance(value, dict):
            raise AppiumError("Appium returned no element rectangle")
        return tuple(int(value.get(k, 0)) for k in ("x", "y", "width", "height"))  # type: ignore[return-value]

    def attribute(self, element: str, name: str) -> str | None:
        value = self._call("GET", self._el(element) + "/attribute/" + quote(name, safe=""))
        return None if value is None else str(value)

    def click(self, element: str) -> None:
        self._call("POST", self._el(element) + "/click")

    def clear(self, element: str) -> None:
        self._call("POST", self._el(element) + "/clear")

    def type_text(self, element: str, text: str) -> None:
        self._call("POST", self._el(element) + "/value", {"text": text, "value": list(text)})

    def press_key(self, keycode: int) -> None:
        self._mobile("pressKey", {"keycode": keycode})

    def swipe(self, direction: str, area: tuple[int, int, int, int]) -> None:
        left, top, right, bottom = area
        self._mobile(
            "swipeGesture",
            {
                "left": left,
                "top": top,
                "width": max(1, right - left),
                "height": max(1, bottom - top),
                "direction": direction,
                "percent": 0.6,
            },
        )

    def launch(self, package: str, activity: str | None) -> None:
        if activity:
            component = f"{package}/{activity}"
            self._mobile("startActivity", {"intent": component, "wait": True})
            return
        try:
            self._mobile("activateApp", {"appId": package})
        except AppiumError as exc:
            raise _launcher_hint(exc, package) from None

    def deep_link(self, url: str) -> None:
        self._mobile("deepLink", {"url": url})

    def screenshot_png(self) -> bytes:
        value = self._call("GET", "/screenshot")
        try:
            return base64.b64decode(str(value), validate=True)
        except (binascii.Error, ValueError):
            raise AppiumError("Appium returned a screenshot that is not base64") from None

    def current_app(self) -> str:
        package = self._mobile("getCurrentPackage")
        activity = self._mobile("getCurrentActivity")
        return f"{package}/{activity}" if activity else str(package or "")

    def crash_log(self) -> list[str]:
        """Crash and ANR lines from logcat since the session started (not the whole log,
        which can carry other apps' data)."""
        value = self._call("POST", "/se/log", {"type": "logcat"})
        lines = []
        for entry in value if isinstance(value, list) else []:
            message = str(entry.get("message", "")) if isinstance(entry, dict) else ""
            if _CRASH.search(message):
                # Dropped, never cut: a cut could split a secret past the runner's scrubbing.
                lines.append(message if len(message) <= 20_000 else "crash line too long to show")
        return lines

    def close(self) -> None:
        """End the session so the device is free for the next run. A session Appium already
        ended is fine; anything else is reported, because the device may still be held (Appium
        frees it after ``newCommandTimeout``, 300 s)."""
        try:
            _request(self._base, "DELETE", None, self._timeout)
        except AppiumError as exc:
            if exc.code != "invalid session id":  # anything but "already ended"
                print(
                    f"Warning: could not end the Appium session ({exc}); the device may stay "
                    "busy for up to 5 minutes.",
                    file=sys.stderr,
                )
