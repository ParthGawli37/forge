"""The Appium client and the ``run --android``, ``inspect`` and ``devices`` commands, against a
fake Appium server that speaks the W3C WebDriver wire format over HTTP and drives the fake app."""

from __future__ import annotations

import base64
import json
import re
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import unquote

import pytest

from forge_agent import adb, cli
from forge_agent.appium import AppiumError, AppiumSession, Target, capabilities, server_status
from forge_agent.fake_android import PASSWORD, FakeApp
from forge_agent.uia import parse_source

ELEMENT = "element-6066-11e4-a52e-4f735466cecf"


class FakeAppium:
    """One fake device behind a W3C endpoint. ``requests`` records (method, path, body)."""

    def __init__(self) -> None:
        self.app = FakeApp()
        self.requests: list[tuple[str, str, Any]] = []
        self.caps: dict[str, Any] = {}
        self.fail_session = False
        self.extra_log: list[dict[str, str]] = []

    def handle(self, method: str, path: str, body: Any) -> tuple[int, Any]:
        self.requests.append((method, path, body))
        app = self.app
        if path == "/status":
            return 200, {"ready": True, "build": {"version": "2.19.0"}}
        if path == "/session" and method == "POST":
            if self.fail_session:
                return 500, {"error": "session not created", "message": "Could not find a device"}
            if body["capabilities"]["alwaysMatch"].get("appium:appPackage") == "com.hidden":
                message = "Unable to resolve the launchable activity of 'com.hidden'"
                return 500, {"error": "session not created", "message": message}
            self.caps = body["capabilities"]["alwaysMatch"]
            return 200, {"sessionId": "s/1", "capabilities": self.caps}
        m = re.match(r"^/session/s%2F1(/.*)?$", path)
        if not m:
            return 404, {"error": "invalid session id", "message": "no such session"}
        rest = m.group(1) or ""
        el = re.match(r"^/element/([^/]+)/(\w+)(?:/[^/]+)?$", rest)
        element = base64.urlsafe_b64decode(unquote(el.group(1))).decode() if el else ""
        match (method, rest if not el else el.group(2)):
            case ("DELETE", ""):
                app.close()
                return 200, None
            case ("GET", "/source"):
                return 200, app.source()
            case ("POST", "/elements"):
                found = app.find_xpath(body["value"])
                ids = [base64.urlsafe_b64encode(x.encode()).decode() for x in found]
                return 200, [{ELEMENT: i} for i in ids]
            case ("GET", "rect"):
                x, y, w, h = app.rect(element)
                return 200, {"x": x, "y": y, "width": w, "height": h}
            case ("GET", "attribute"):
                return 200, app.attribute(element, unquote(path.rsplit("/", 1)[1]))
            case ("POST", "click"):
                app.click(element)
                return 200, None
            case ("POST", "clear"):
                app.clear(element)
                return 200, None
            case ("POST", "value"):
                app.type_text(element, body["text"])
                return 200, None
            case ("GET", "/screenshot"):
                return 200, base64.b64encode(app.screenshot_png()).decode()
            case ("POST", "/se/log"):
                return 200, [
                    {"message": "I ActivityManager: Start proc com.demo"},
                    {"message": "E AndroidRuntime: FATAL EXCEPTION: main"},
                    *self.extra_log,
                ]
            case ("POST", "/execute/sync"):
                return 200, self.mobile(body["script"], body["args"][0])
        return 404, {"error": "unknown command", "message": f"{method} {rest}"}

    def mobile(self, script: str, args: dict[str, Any]) -> Any:
        app = self.app
        match script:
            case "mobile: activateApp":
                app.launch(args["appId"], None)
            case "mobile: startActivity":
                package, _, activity = args["intent"].partition("/")
                app.launch(package, activity)
            case "mobile: pressKey":
                app.press_key(args["keycode"])
            case "mobile: swipeGesture":
                left, top = args["left"], args["top"]
                area = (left, top, left + args["width"], top + args["height"])
                app.swipe(args["direction"], area)
            case "mobile: deepLink":
                app.deep_link(args["url"])
            case "mobile: getCurrentPackage":
                return "com.demo"
            case "mobile: getCurrentActivity":
                return app.current_app().partition("/")[2]
        return None


@pytest.fixture
def appium() -> Iterator[tuple[FakeAppium, str]]:
    fake = FakeAppium()

    class Handler(BaseHTTPRequestHandler):
        def _reply(self, method: str) -> None:
            length = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(length)) if length else None
            status, value = fake.handle(method, self.path, body)
            raw = json.dumps({"value": value}).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self) -> None:
            self._reply("GET")

        def do_POST(self) -> None:
            self._reply("POST")

        def do_DELETE(self) -> None:
            self._reply("DELETE")

        def log_message(self, format: str, *args: object) -> None:
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield fake, f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()


def test_capabilities_keep_app_data_and_name_the_device() -> None:
    caps = capabilities(Target("127.0.0.1:5555", "com.demo/.LoginActivity", "C:/apps/demo.apk"))
    assert caps["appium:noReset"] is True
    assert caps["appium:automationName"] == "UiAutomator2"
    assert caps["appium:udid"] == "127.0.0.1:5555"
    assert caps["appium:appPackage"] == "com.demo"
    assert caps["appium:appActivity"] == ".LoginActivity"
    assert caps["appium:app"] == "C:/apps/demo.apk"


def test_the_client_speaks_w3c(appium: tuple[FakeAppium, str]) -> None:
    fake, url = appium
    session = AppiumSession(url, Target(device="emulator-5554"))
    assert fake.caps["appium:udid"] == "emulator-5554"
    assert "<hierarchy" in session.source()
    [element] = session.find_xpath(
        next(n.xpath for n in parse_source(fake.app.source()).nodes if n.text == "Sign in")
    )
    assert session.rect(element)[2] == 1080
    session.launch("com.demo", None)
    session.launch("com.demo", ".LoginActivity")
    assert fake.app.launched == [("com.demo", None), ("com.demo", ".LoginActivity")]
    assert session.screenshot_png().startswith(b"\x89PNG")
    assert session.current_app() == "com.demo/.LoginActivity"
    assert session.crash_log() == ["E AndroidRuntime: FATAL EXCEPTION: main"]
    session.close()
    assert fake.app.closed


def test_appium_errors_are_readable(appium: tuple[FakeAppium, str]) -> None:
    fake, url = appium
    fake.fail_session = True
    with pytest.raises(AppiumError, match="Could not find a device"):
        AppiumSession(url)
    with pytest.raises(AppiumError, match="cannot reach Appium"):
        AppiumSession("http://127.0.0.1:9", start_timeout=2)
    with pytest.raises(AppiumError, match="http"):
        AppiumSession("file:///etc/passwd")
    assert server_status(url)["build"]["version"] == "2.19.0"


def test_an_app_without_a_launcher_entry_gets_a_hint(appium: tuple[FakeAppium, str]) -> None:
    """BlueStacks hides Settings from the launcher (seen live on 9 Dec)."""
    _fake, url = appium
    with pytest.raises(AppiumError, match=r"no launcher entry.*com\.android\.settings/\.Settings"):
        AppiumSession(url, Target(device="127.0.0.1:5555", app="com.hidden"))


SCENARIO = """scenario: Sign in on the demo app
launch app "com.demo"
type "parth@example.com" into "Email"
type "${env:DEMO_PASSWORD}" into "Password"
tap "Sign in"
expect text "Hello, parth"
scroll to "Bill 12"
"""


def test_run_android_end_to_end(
    appium: tuple[FakeAppium, str],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    fake, url = appium
    monkeypatch.setenv("DEMO_PASSWORD", PASSWORD)
    scenario = tmp_path / "signin.forge"
    scenario.write_text(SCENARIO, encoding="utf-8")
    out = tmp_path / "report"
    code = cli.main(
        ["run", str(scenario), "--android", "--appium", url, "--device", "emulator-5554",
         "--timeout", "1", "--out", str(out)]
    )  # fmt: skip
    printed = capsys.readouterr().out
    assert code == 0, printed
    assert "Running 'Sign in on the demo app' in Android (emulator-5554)" in printed
    report = json.loads((out / "report.json").read_text())
    assert report["driver"] == "android:emulator-5554"
    assert report["status"] == "passed"
    assert report["evidence"]["page_errors"] == ["E AndroidRuntime: FATAL EXCEPTION: main"]
    assert PASSWORD not in (out / "report.json").read_text()
    assert PASSWORD not in (out / "report.html").read_text()
    assert len(list((out / "shots").glob("*.png"))) == 6
    assert fake.app.closed


def test_run_android_refuses_browser_only_steps_before_starting(
    appium: tuple[FakeAppium, str], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    fake, url = appium
    scenario = tmp_path / "web.forge"
    scenario.write_text('expect title "Home"\n', encoding="utf-8")
    assert cli.main(["run", str(scenario), "--android", "--appium", url]) == 2
    assert "no page title" in capsys.readouterr().err
    assert fake.requests == []


def test_inspect_lists_elements_with_scenario_lines(
    appium: tuple[FakeAppium, str], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _, url = appium
    out = tmp_path / "inspect"
    assert cli.main(["inspect", "--appium", url, "--out", str(out)]) == 0
    printed = capsys.readouterr().out
    assert 'tap "Sign in"' in printed
    assert 'type "..." into "Password"' in printed
    data = json.loads((out / "inspect.json").read_text())
    assert data["app"] == "com.demo/.LoginActivity"
    assert (out / "screen.png").exists() and (out / "inspect.html").exists()


def test_devices_lists_adb_devices_and_appium(
    appium: tuple[FakeAppium, str],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _, url = appium
    calls: list[tuple[str, ...]] = []

    def fake_adb(_adb: str, *args: str) -> str:
        calls.append(args)
        if args[0] == "connect":
            return "connected to 127.0.0.1:5555\n"
        return (
            "List of devices attached\n"
            "127.0.0.1:5555 device product:BlueStacks model:Pixel_7 device:x transport_id:1\n"
            "emulator-5556 offline\n"
        )

    monkeypatch.setattr(adb, "find_adb", lambda: "adb")
    monkeypatch.setattr(adb, "_adb", fake_adb)
    assert cli.main(["devices", "--connect", "127.0.0.1:5555", "--appium", url]) == 0
    printed = capsys.readouterr().out
    assert calls == [("connect", "127.0.0.1:5555"), ("devices", "-l")]
    assert "127.0.0.1:5555" in printed and "ready" in printed and "Pixel 7" in printed
    assert "emulator-5556" in printed and "offline" in printed
    assert "Appium 2.19.0 is running" in printed


@pytest.mark.parametrize("address", ["127.0.0.1", "host:port", "a b:1", "-s:1"])
def test_connect_takes_only_host_and_port(address: str) -> None:
    with pytest.raises(adb.AdbError):
        adb.connect("adb", address)


def test_closing_warns_only_when_the_session_may_still_hold_the_device(
    appium: tuple[FakeAppium, str], capsys: pytest.CaptureFixture[str]
) -> None:
    _, url = appium
    session = AppiumSession(url)
    session._base = session._base.replace("s%2F1", "gone")  # Appium already ended it
    session.close()
    assert capsys.readouterr().err == ""
    offline = AppiumSession(url)
    offline._base = "http://127.0.0.1:9/session/x"
    offline._timeout = 2
    offline.close()
    assert "may stay busy" in capsys.readouterr().err


def test_oversized_appium_errors_are_dropped_not_cut(appium: tuple[FakeAppium, str]) -> None:
    from forge_agent.appium import _message

    secret = "tail-secret "
    raw = json.dumps({"value": {"error": "unknown error", "message": "x" * 19_995 + secret}})
    message, code = _message(raw.encode())
    assert code == "unknown error" and "tail" not in message and "too long" in message
    exact = json.dumps({"value": {"error": "e", "message": "boom " + secret}})
    assert _message(exact.encode())[0].endswith(secret)  # trailing whitespace kept for scrubbing


def test_oversized_crash_lines_are_dropped_not_cut(appium: tuple[FakeAppium, str]) -> None:
    fake, url = appium
    fake.extra_log = [{"message": "E AndroidRuntime: FATAL " + "x" * 19_990 + "tail-secret"}]
    session = AppiumSession(url, Target(device="emulator-5554"))
    lines = session.crash_log()
    assert lines[1] == "crash line too long to show"
    assert not any("tail" in line for line in lines)
