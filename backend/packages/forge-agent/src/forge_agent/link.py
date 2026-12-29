"""``forge-agent connect``: let FORGE's chat drive this computer.

The agent connects OUT to FORGE (no port is opened here), says what it can drive (installed
browsers, Android devices and emulators), long-polls for jobs and posts results. One browser or
app session stays open between jobs, so a chat can open a site, look at it, then run steps.

Jobs: open_website, open_app, look, run_steps, run_suite, close.
"""

from __future__ import annotations

import base64
import contextlib
import functools
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from defusedxml import ElementTree as ET
from collections.abc import Callable
from pathlib import Path
from typing import Any

from forge_agent import __version__
from forge_agent.driver import Driver
from forge_agent.language import parse_line
from forge_agent.runner import run_scenario
from forge_agent.steps import Scenario, ScenarioError

HELLO_EVERY_S = 30
TEXT_LIMIT = 4000
MAX_ELEMENTS = 80
SHOT_LIMIT = 1_500_000  # bytes of base64 sent back for the chat to show

_LOOK_JS = """() => {
  const seen = []; const out = [];
  const name = (e) => (e.getAttribute('aria-label') || e.innerText || e.value ||
    e.getAttribute('placeholder') || e.getAttribute('title') || e.getAttribute('name') ||
    e.id || '').trim().replace(/\\s+/g, ' ').slice(0, 80);
  for (const e of document.querySelectorAll(
      'a, button, input, select, textarea, [role=button], [role=link], [role=tab], ' +
      '[role=menuitem], [role=checkbox], [contenteditable=true]')) {
    const r = e.getBoundingClientRect();
    if (!r.width || !r.height || getComputedStyle(e).visibility === 'hidden') continue;
    const tag = e.tagName.toLowerCase();
    const kind = e.getAttribute('role') || (tag === 'input' ? 'input:' + (e.type || 'text') : tag);
    let label = '';
    if (e.labels && e.labels[0]) label = e.labels[0].innerText.trim().slice(0, 60);
    const n = label || name(e);
    const key = kind + '|' + n;
    if (!n || seen.includes(key)) continue;
    seen.push(key); out.push(kind + ' "' + n + '"');
    if (out.length >= MAX) break;
  }
  return out;
}""".replace("MAX", str(MAX_ELEMENTS))


# ---- what this computer can drive ---------------------------------------------------------


def _windows_paths(*parts: str) -> list[Path]:
    roots = [os.environ.get(v) for v in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA")]
    return [Path(r, *parts) for r in roots if r]


def detect_browsers() -> list[dict[str, str]]:
    """Chrome and Edge installed on this computer, plus Playwright's own browsers if they were
    downloaded (``playwright install``)."""
    found: list[dict[str, str]] = []
    system = platform.system()
    installed = {
        "chrome": (
            _windows_paths("Google", "Chrome", "Application", "chrome.exe"),
            [Path("/Applications/Google Chrome.app")],
            ["google-chrome", "google-chrome-stable"],
            "Google Chrome",
        ),
        "msedge": (
            _windows_paths("Microsoft", "Edge", "Application", "msedge.exe"),
            [Path("/Applications/Microsoft Edge.app")],
            ["microsoft-edge", "microsoft-edge-stable"],
            "Microsoft Edge",
        ),
    }
    for browser_id, (win, mac, names, label) in installed.items():
        paths = win if system == "Windows" else mac if system == "Darwin" else []
        if any(p.exists() for p in paths) or any(shutil.which(n) for n in names):
            found.append({"id": browser_id, "label": label})
    try:
        from playwright.sync_api import sync_playwright

        with sync_playwright() as pw:
            for engine, label in (
                (pw.chromium, "Chromium (Playwright)"),
                (pw.firefox, "Firefox (Playwright)"),
                (pw.webkit, "WebKit / Safari engine (Playwright)"),
            ):
                try:
                    if Path(engine.executable_path).exists():
                        found.append({"id": engine.name, "label": label})
                except Exception:  # noqa: S112 - a browser Playwright can't locate is just absent
                    continue
    except Exception:  # noqa: S110 - Playwright itself missing: installed browsers still count
        pass
    return found


def _emulator_binary() -> str | None:
    for variable in ("ANDROID_HOME", "ANDROID_SDK_ROOT"):
        root = os.environ.get(variable)
        if root:
            for name in ("emulator.exe", "emulator"):
                candidate = Path(root) / "emulator" / name
                if candidate.is_file():
                    return str(candidate)
    return shutil.which("emulator")


def detect_devices(*, try_bluestacks: bool = False) -> tuple[list[dict[str, Any]], list[str]]:
    """Android devices adb can see (phones, BlueStacks, running emulators) and emulators
    (AVDs) that can be started."""
    from forge_agent.adb import AdbError, connect, find_adb, list_devices

    notes: list[str] = []
    devices: list[dict[str, Any]] = []
    adb = find_adb()
    if adb is None:
        notes.append("adb not found: Android devices are unavailable")
    else:
        try:
            found = list_devices(adb)
            if not found and try_bluestacks:
                try:
                    connect(adb, "127.0.0.1:5555")  # BlueStacks with ADB turned on
                    found = list_devices(adb)
                except AdbError:
                    pass
            for d in found:
                label = d.model or d.serial
                if d.serial.startswith(("127.0.0.1:", "localhost:")):
                    label = f"{label} (BlueStacks or emulator on {d.serial})"
                devices.append({"id": d.serial, "label": label, "ready": d.ready})
        except AdbError as exc:
            notes.append(f"adb failed: {exc}")
    emulator = _emulator_binary()
    if emulator:
        try:
            done = subprocess.run(  # noqa: S603 - fixed arguments
                [emulator, "-list-avds"], capture_output=True, text=True, timeout=20, check=False
            )
            running = {d["id"] for d in devices}
            for avd in done.stdout.split():
                if avd and not avd.startswith("INFO") and f"avd:{avd}" not in running:
                    devices.append(
                        {
                            "id": f"avd:{avd}",
                            "label": f"Emulator {avd} (starts on use)",
                            "ready": True,
                        }
                    )
        except (OSError, subprocess.TimeoutExpired):
            pass
    return devices, notes


# ---- the agent --------------------------------------------------------------------------


class Agent:
    """Owns the open session and runs jobs. Every job returns (ok, result)."""

    def __init__(self, out_root: Path, appium: str, browsers: list[dict[str, str]]) -> None:
        self.out_root = out_root
        self.appium = appium
        self.browsers = browsers
        self.devices: list[dict[str, Any]] = []
        self.notes: list[str] = []
        self.driver: Driver | None = None
        self.target: str | None = None
        self.appium_proc: subprocess.Popen[bytes] | None = None
        self.refresh(first=True)

    def refresh(self, *, first: bool = False) -> None:
        self.devices, self.notes = detect_devices(try_bluestacks=first)

    def inventory(self) -> dict[str, Any]:
        session = None
        if self.driver is not None:
            try:
                location = self.driver.current_location()
            except Exception:
                location = "?"
            session = {"target": self.target, "location": location}
        return {
            "agent_version": __version__,
            "platform": platform.system(),
            "browsers": self.browsers,
            "devices": self.devices,
            "notes": self.notes,
            "session": session,
        }

    def handle(self, kind: str, args: dict[str, Any]) -> tuple[bool, dict[str, Any]]:
        jobs: dict[str, Callable[[dict[str, Any]], dict[str, Any]]] = {
            "open_website": self.open_website,
            "open_app": self.open_app,
            "look": lambda _a: self.look(),
            "run_steps": self.run_steps,
            "run_suite": self.run_suite,
            "close": self._close_job,
        }
        job = jobs.get(kind)
        if job is None:
            return False, {"error": f"this agent does not know the job {kind!r}; update it"}
        try:
            return True, job(args)
        except Exception as exc:  # a failed job is reported to the chat, never a crashed agent
            message = str(exc).strip().splitlines()[0][:500] if str(exc).strip() else ""
            return False, {"error": f"{exc.__class__.__name__}: {message}"}

    # -- sessions --

    def close(self) -> None:
        if self.driver is not None:
            try:
                self.driver.close()
            finally:
                self.driver = None
                self.target = None

    def _close_job(self, _args: dict[str, Any]) -> dict[str, Any]:
        self.close()
        return {"closed": True}

    def open_website(self, args: dict[str, Any]) -> dict[str, Any]:
        from forge_agent.browser import BROWSERS, BrowserDriver
        from forge_agent.steps import Action, Step, check_url

        target = args.get("target") or (self.browsers[0]["id"] if self.browsers else "chromium")
        if target not in BROWSERS:
            raise ValueError(f"unknown browser {target!r}")
        url = str(args["url"])
        check_url(url)
        self.close()
        self.driver = BrowserDriver(target, headless=False)
        self.target = target
        self.driver.perform(Step(Action.OPEN, value=url), url)
        return self.look()

    def _ensure_appium(self) -> None:
        from forge_agent.appium import AppiumError, server_status

        try:
            server_status(self.appium, timeout=3)
            return
        except AppiumError:
            pass
        appium = shutil.which("appium") or shutil.which("appium.cmd")
        if appium is None:
            raise RuntimeError(
                "Appium is not running and not installed: npm i -g appium && "
                "appium driver install uiautomator2"
            )
        port = self.appium.rsplit(":", 1)[-1].strip("/") or "4723"
        self.appium_proc = subprocess.Popen(  # noqa: S603 - fixed arguments
            [appium, "--address", "127.0.0.1", "--port", port],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        for _ in range(60):
            time.sleep(1)
            try:
                server_status(self.appium, timeout=2)
                return
            except AppiumError:
                continue
        raise RuntimeError("Appium did not start within 60 seconds")

    def _start_avd(self, name: str) -> str:
        from forge_agent.adb import find_adb, list_devices

        emulator = _emulator_binary()
        adb = find_adb()
        if emulator is None or adb is None:
            raise RuntimeError("the Android emulator or adb is not installed")
        before = {d.serial for d in list_devices(adb)}
        subprocess.Popen(  # noqa: S603 - fixed arguments, the AVD name came from -list-avds
            [emulator, "-avd", name], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
        )
        for _ in range(180):
            time.sleep(2)
            fresh = [
                d
                for d in list_devices(adb)
                if d.serial not in before and d.ready and d.serial.startswith("emulator-")
            ]
            if fresh:
                serial = fresh[0].serial
                done = subprocess.run(  # noqa: S603 - fixed arguments
                    [adb, "-s", serial, "shell", "getprop", "sys.boot_completed"],
                    capture_output=True,
                    text=True,
                    timeout=20,
                    check=False,
                )
                if done.stdout.strip() == "1":
                    return serial
        raise RuntimeError(f"the emulator {name} did not boot within 6 minutes")

    def open_app(self, args: dict[str, Any]) -> dict[str, Any]:
        from forge_agent.android import AndroidDriver
        from forge_agent.appium import AppiumSession, Target

        device = args.get("target")
        if device and device.startswith("avd:"):
            device = self._start_avd(device[4:])
        apk = args.get("apk")
        if apk and not Path(apk).is_file():
            raise FileNotFoundError(f"{apk} is not a file on this computer")
        self._ensure_appium()
        self.close()
        session = AppiumSession(self.appium, Target(device, args.get("app"), apk))
        self.driver = AndroidDriver(session, device=device or "", timeout_s=10)
        self.target = f"android:{device or 'default'}"
        self.refresh()
        return self.look()

    def _need(self) -> Driver:
        if self.driver is None:
            raise RuntimeError("nothing is open: open a website or an app first")
        return self.driver

    def look(self) -> dict[str, Any]:
        driver = self._need()
        result: dict[str, Any] = {"target": self.target, "location": driver.current_location()}
        page = getattr(driver, "page", None)
        if page is not None:
            result["title"] = page.title()
            result["text"] = page.locator("body").inner_text(timeout=5000)[:TEXT_LIMIT]
            result["elements"] = page.evaluate(_LOOK_JS)
            shot = page.screenshot(type="jpeg", quality=55)
        else:
            from forge_agent.uia import interesting, suggest

            screen = driver.screen()  # type: ignore[attr-defined]
            result["elements"] = [suggest(screen, n) for n in interesting(screen)][:MAX_ELEMENTS]
            shot = driver.session.screenshot_png()  # type: ignore[attr-defined]
        encoded = base64.b64encode(shot).decode()
        if len(encoded) <= SHOT_LIMIT:
            result["screenshot"] = (
                "data:image/jpeg;base64," if page else "data:image/png;base64,"
            ) + encoded
        return result

    def run_steps(self, args: dict[str, Any]) -> dict[str, Any]:
        driver = self._need()
        steps = []
        for i, line in enumerate(args.get("steps", []), start=1):
            step = parse_line(line, i)
            if step is not None:
                steps.append(step)
        if not steps:
            raise ScenarioError("no steps to run")
        out = _new_dir(self.out_root, time.strftime("chat-%Y%m%d-%H%M%S"))
        reset = getattr(driver, "reset_evidence", None)
        if callable(reset):  # report only what this run saw
            reset()
        run = run_scenario(Scenario(name="Chat steps", steps=steps), driver, out)
        result: dict[str, Any] = {
            "status": run.status.value,
            "counts": run.counts,
            "steps": [
                {
                    k: v
                    for k, v in {
                        "step": s.description,
                        "status": s.status.value,
                        "found_by": s.found_by,
                        "error": s.error,
                        "note": s.note,
                    }.items()
                    if v
                }
                for s in run.steps
            ],
            "report_folder": str(out),
        }
        evidence = run.evidence
        problems = [*evidence.page_errors, *evidence.console_errors][:10]
        if problems:
            result["page_errors"] = problems
        with contextlib.suppress(Exception):  # the step results matter more than the look
            result["now"] = self.look()
        return result

    def run_suite(self, args: dict[str, Any]) -> dict[str, Any]:
        from forge_agent.suites import pack_results, run_suite

        project = Path(str(args["dir"])).expanduser()
        out = _new_dir(self.out_root, time.strftime(f"suite-{args['runner']}-%Y%m%d-%H%M%S"))
        log: list[str] = []

        def runner(argv: list[str], cwd: Path) -> int:
            done = subprocess.run(  # noqa: S603 - the tester confirmed this run in the chat
                argv, cwd=cwd, capture_output=True, text=True, check=False, timeout=14 * 60
            )
            log.extend((done.stdout + "\n" + done.stderr).splitlines()[-40:])
            return done.returncode

        result = run_suite(
            str(args["runner"]), project, out, list(args.get("args", [])), runner=runner
        )
        packed = out / "forge-results.zip"
        count = pack_results(result, project, packed) if result.files else 0
        return {
            "exit_code": result.exit_code,
            "result_files": count,
            "totals": _junit_totals(result.files),
            "zip": str(packed) if count else None,
            "output_tail": "\n".join(log)[-3000:],
        }


def _new_dir(base: Path, stamp: str) -> Path:
    """A fresh folder per job, made atomically so two jobs never share one."""
    base.mkdir(parents=True, exist_ok=True)
    for n in range(1, 1000):
        candidate = base / (stamp if n == 1 else f"{stamp}-{n}")
        try:
            candidate.mkdir()
        except FileExistsError:
            continue
        return candidate
    raise OSError(f"too many report folders named {stamp}")


def _junit_totals(files: list[Path]) -> dict[str, int]:
    totals = {"tests": 0, "failures": 0, "errors": 0, "skipped": 0}
    for path in files:
        if path.suffix.lower() != ".xml":
            continue
        try:
            root = ET.parse(path).getroot()  # noqa: S314 - the tester's own result files
        except ET.ParseError:
            continue
        suites = [root] if root.tag == "testsuite" else root.iter("testsuite")
        for suite in suites:
            for key in totals:
                try:
                    totals[key] += int(float(suite.get(key, "0")))
                except ValueError:
                    continue
    return totals


# ---- talking to FORGE -------------------------------------------------------------------


class Link:
    def __init__(self, server: str, token: str, timeout: float = 40) -> None:
        self.base = server.rstrip("/") + "/api/v1/agent"
        self.token = token
        self.timeout = timeout

    def call(self, method: str, path: str, body: dict[str, Any] | None = None) -> Any:
        data = None if body is None else json.dumps(body).encode()
        request = urllib.request.Request(  # noqa: S310 - the tester's own FORGE address
            self.base + path,
            data=data,
            method=method,
            headers={
                "Authorization": f"Bearer {self.token}",
                "Content-Type": "application/json",
                "x-forge-csrf": "1",
            },
        )
        with urllib.request.urlopen(request, timeout=self.timeout) as response:  # noqa: S310
            raw = response.read()
        return json.loads(raw) if raw else None


def _with_heartbeat(
    link: Link, inventory: dict[str, Any], work: Callable[[], tuple[bool, dict[str, Any]]]
) -> tuple[bool, dict[str, Any]]:
    """Keep saying hello while a long job runs, with the inventory taken before it started
    (the browser driver belongs to this thread only)."""
    stop = threading.Event()

    def beat() -> None:
        while not stop.wait(HELLO_EVERY_S):
            with contextlib.suppress(Exception):
                link.call("POST", "/hello", {"inventory": inventory})

    thread = threading.Thread(target=beat, daemon=True)
    thread.start()
    try:
        return work()
    finally:
        stop.set()


def serve(link: Link, agent: Agent, *, once: bool = False) -> None:
    last_hello = 0.0
    failures = 0
    while True:
        try:
            if time.monotonic() - last_hello > HELLO_EVERY_S:
                agent.refresh()
                link.call("POST", "/hello", {"inventory": agent.inventory()})
                if not last_hello:
                    print("Connected to FORGE. Chat away; press Ctrl+C to stop.", flush=True)
                last_hello = time.monotonic()
            answer = link.call("GET", "/next?wait=25")
            failures = 0
            job = (answer or {}).get("job")
            if job:
                print(f"> {job['tool']}", flush=True)  # args can hold typed values
                ok, result = _with_heartbeat(
                    link,
                    agent.inventory(),
                    functools.partial(agent.handle, job["tool"], answer.get("args", {})),
                )
                print(f"  {'done' if ok else 'failed: ' + str(result.get('error'))}", flush=True)
                link.call("POST", f"/jobs/{job['id']}", {"ok": ok, "result": result})
                link.call("POST", "/hello", {"inventory": agent.inventory()})
                last_hello = time.monotonic()
        except urllib.error.HTTPError as exc:
            if exc.code == 401:
                print(
                    "FORGE refused the token. Copy a fresh command from the chat.", file=sys.stderr
                )
                return
            failures += 1
            print(f"FORGE answered {exc.code}; retrying", file=sys.stderr)
            time.sleep(min(30, 2**failures))
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            failures += 1
            print(f"Can't reach FORGE ({exc}); retrying", file=sys.stderr)
            last_hello = 0.0 if failures > 1 else last_hello
            time.sleep(min(30, 2**failures))
        if once:
            return


def connect(server: str, token: str, out_root: Path | None, appium: str) -> int:
    out = out_root or Path(tempfile.gettempdir()) / "forge-agent"
    out.mkdir(parents=True, exist_ok=True)
    print("Looking for browsers and Android devices...", flush=True)
    agent = Agent(out, appium, detect_browsers())
    names = [b["label"] for b in agent.browsers] + [d["label"] for d in agent.devices]
    print("Found: " + (", ".join(names) or "nothing yet"), flush=True)
    try:
        serve(Link(server, token), agent)
    except KeyboardInterrupt:
        pass
    finally:
        agent.close()
        if agent.appium_proc is not None:
            agent.appium_proc.terminate()
    return 0
