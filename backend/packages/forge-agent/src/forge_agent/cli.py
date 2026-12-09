"""``forge-agent``: run scenarios in a live browser or an Android app, explore pages, inspect
app screens, check scenario files. ``pack`` zips run folders for FORGE's import. ``suite`` runs
a Maven, Gradle, pytest or Robot Framework suite and packs its results.

Exit codes: 0 passed, 1 a step failed, 2 the scenario or the command is wrong.
"""

from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime
from pathlib import Path

from forge_agent import __version__
from forge_agent.adb import AdbError
from forge_agent.appium import DEFAULT_SERVER, AppiumError
from forge_agent.browser import BROWSERS, BrowserDriver
from forge_agent.driver import Driver
from forge_agent.language import load_scenario
from forge_agent.pack import PackError, pack
from forge_agent.runner import StepResult, run_scenario
from forge_agent.steps import Scenario, ScenarioError, check_url
from forge_agent.suites import TOOLS, SuiteError, pack_results, run_suite

_MARK = {"passed": "PASS", "failed": "FAIL", "skipped": "SKIP"}


def _browser_args(p: argparse.ArgumentParser) -> None:
    p.add_argument(
        "--browser",
        choices=BROWSERS,
        default="chromium",
        help="chrome and msedge use the browser already installed on this computer",
    )
    p.add_argument("--headless", action="store_true", help="hide the browser window")
    p.add_argument("--slow-mo", type=int, default=0, metavar="MS", help="pause between actions")
    p.add_argument("--timeout", type=float, default=10, metavar="SECONDS", help="per step")
    p.add_argument("--out", type=Path, default=None, help="report folder")


def _android_args(p: argparse.ArgumentParser, *, switch: bool = True) -> None:
    group = p.add_argument_group("Android (Appium with UiAutomator2)")
    if switch:
        group.add_argument("--android", action="store_true", help="run on an Android device")
    group.add_argument("--appium", default=DEFAULT_SERVER, metavar="URL", help="Appium server")
    group.add_argument(
        "--device", metavar="SERIAL", help="adb serial, e.g. 127.0.0.1:5555 for BlueStacks"
    )
    group.add_argument("--app", metavar="PACKAGE[/ACTIVITY]", help="app to start")
    group.add_argument("--apk", type=Path, metavar="FILE", help="install this .apk first")


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="forge-agent", description=__doc__)
    parser.add_argument("--version", action="version", version=f"forge-agent {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    run = sub.add_parser("run", help="run a scenario file in a live browser")
    run.add_argument("scenario", type=Path)
    _browser_args(run)
    _android_args(run)

    inspect = sub.add_parser(
        "inspect", help="list what is on an Android screen and how to name it in a scenario"
    )
    _android_args(inspect, switch=False)
    inspect.add_argument("--out", type=Path, default=None, help="report folder")

    devices = sub.add_parser("devices", help="list Android devices and check Appium")
    devices.add_argument("--connect", metavar="HOST:PORT", help="adb connect (BlueStacks)")
    devices.add_argument("--appium", default=DEFAULT_SERVER, metavar="URL")

    explore = sub.add_parser("explore", help="read a page and draft test cases from it")
    explore.add_argument("url")
    _browser_args(explore)

    check = sub.add_parser("check", help="check a scenario file without opening a browser")
    check.add_argument("scenario", type=Path)

    packer = sub.add_parser(
        "pack", help="zip run folders (report.json and screenshots) to import into FORGE"
    )
    packer.add_argument("folders", type=Path, nargs="+")
    packer.add_argument("-o", "--output", type=Path, default=Path("forge-runs.zip"))

    suite = sub.add_parser(
        "suite",
        help="run a Maven, Gradle, pytest or Robot Framework suite and pack its results",
        description="Everything after -- goes to the tool, e.g. "
        "forge-agent suite maven --dir shop -- test -Dtest=LoginTest. With nothing after it, "
        "Maven and Gradle run test, pytest its defaults and Robot the current folder.",
    )
    suite.add_argument("tool", choices=TOOLS)
    suite.add_argument("--dir", type=Path, default=Path(), help="project folder (default: here)")
    suite.add_argument("--out", type=Path, default=None, help="report folder")
    suite.add_argument("args", nargs="*", help="after --, passed to the tool")

    link = sub.add_parser("connect", help="let FORGE's chat drive browsers and apps here")
    link.add_argument("--server", default="http://localhost:8080", help="FORGE's address")
    link.add_argument(
        "--token", default=None, help="from 'Connect your PC' in the chat (or FORGE_AGENT_TOKEN)"
    )
    link.add_argument("--appium", default=DEFAULT_SERVER, metavar="URL")
    link.add_argument("--out", type=Path, default=None, help="report folder")
    return parser


def _out_dir(given: Path | None, kind: str) -> Path:
    """A new folder per run, created atomically so two runs started together never share
    (and overwrite) one."""
    if given:
        return given
    base = Path("forge-reports")
    base.mkdir(exist_ok=True)
    stamp = f"{datetime.now():%Y%m%d-%H%M%S}-{kind}"
    for n in range(1, 1000):
        candidate = base / (stamp if n == 1 else f"{stamp}-{n}")
        try:
            candidate.mkdir()
        except FileExistsError:
            continue
        return candidate
    raise OSError(f"too many report folders named {stamp}")


def _print_step(r: StepResult) -> None:
    # Already scrubbed by the runner; shortened only for the terminal.
    error = (r.error or "").strip().splitlines()[0][:300] if r.error and r.error.strip() else ""
    extra = f"  ({error})" if error else ""
    print(f"  {_MARK[r.status.value]}  {r.index:02d}  {r.description}{extra}", flush=True)


def main(argv: list[str] | None = None) -> int:
    given = list(sys.argv[1:] if argv is None else argv)
    tail: list[str] = []
    if given[:1] == ["suite"] and "--" in given:  # everything after -- belongs to the tool
        cut = given.index("--")
        given, tail = given[:cut], given[cut + 1 :]
    args = _parser().parse_args(given)
    if args.command == "suite":
        args.args = [*args.args, *tail]
    try:
        if args.command == "check":
            scenario = load_scenario(args.scenario)
            print(f"OK: '{scenario.name}' has {len(scenario.steps)} steps")
            for i, step in enumerate(scenario.steps, start=1):
                print(f"  {i:02d}  {step.describe()}")
            return 0
        if args.command == "run":
            return _run(args)
        if args.command == "connect":
            from forge_agent.link import connect

            token = args.token or os.environ.get("FORGE_AGENT_TOKEN", "")
            if not token:
                print("Give --token (from 'Connect your PC' in FORGE's chat).", file=sys.stderr)
                return 2
            return connect(args.server, token, args.out, args.appium)
        if args.command == "inspect":
            return _inspect(args)
        if args.command == "devices":
            return _devices(args)
        if args.command == "suite":
            return _suite(args)
        if args.command == "pack":
            count = pack(args.folders, args.output)
            print(f"Packed {count} run(s) into {args.output}. Import it in FORGE under Test runs.")
            return 0
        return _explore(args)
    except (AppiumError, AdbError) as exc:
        print(f"Android: {exc}", file=sys.stderr)
        return 2
    except SuiteError as exc:
        print(f"Suite: {exc}", file=sys.stderr)
        return 2
    except PackError as exc:
        print(f"Cannot pack: {exc}", file=sys.stderr)
        return 2
    except ScenarioError as exc:
        print(f"Scenario problem: {exc}", file=sys.stderr)
        return 2
    except OSError as exc:
        print(f"Cannot read or write a file: {exc}", file=sys.stderr)
        return 2


def _driver(args: argparse.Namespace) -> BrowserDriver:
    return BrowserDriver(
        args.browser,
        headless=args.headless,
        slow_mo_ms=args.slow_mo,
        timeout_ms=int(args.timeout * 1000),
    )


def _android_driver(args: argparse.Namespace) -> Driver:
    from forge_agent.android import AndroidDriver
    from forge_agent.appium import AppiumSession, Target

    apk = str(args.apk.resolve()) if args.apk else None
    if apk and not args.apk.is_file():
        raise OSError(f"{args.apk} is not a file")
    session = AppiumSession(args.appium, Target(args.device, args.app, apk))
    return AndroidDriver(session, device=args.device or "", timeout_s=args.timeout)


def _check_android(scenario: Scenario) -> None:
    from forge_agent.android import UNSUPPORTED

    for step in scenario.steps:
        if step.action in UNSUPPORTED:
            raise ScenarioError(UNSUPPORTED[step.action], step.line)


def _run(args: argparse.Namespace) -> int:
    from forge_agent.report import write_run_report

    scenario = load_scenario(args.scenario)
    if args.android:
        _check_android(scenario)
    out = _out_dir(args.out, "run")
    where = f"Android ({args.device or 'the connected device'})" if args.android else args.browser
    print(f"Running '{scenario.name}' in {where} ({len(scenario.steps)} steps)")
    driver = _android_driver(args) if args.android else _driver(args)
    try:
        result = run_scenario(scenario, driver, out, on_step=_print_step)
    finally:
        driver.close()
    report = write_run_report(result, out)
    c = result.counts
    print(
        f"{result.status.value.upper()}: {c['passed']} passed, {c['failed']} failed, "
        f"{c['skipped']} skipped. Report: {report}"
    )
    return 0 if result.status.value == "passed" else 1


def _inspect(args: argparse.Namespace) -> int:
    from forge_agent.android import AndroidDriver
    from forge_agent.report import write_inspect_report
    from forge_agent.uia import interesting, suggest

    args.timeout = 10
    driver = _android_driver(args)
    assert isinstance(driver, AndroidDriver)  # noqa: S101 - built just above
    try:
        screen = driver.screen()
        out = _out_dir(args.out, "inspect")
        out.mkdir(parents=True, exist_ok=True)
        driver.screenshot(out / "screen.png")
        app = driver.current_location()
    finally:
        driver.close()
    nodes = interesting(screen)
    report = write_inspect_report(app, screen, nodes, out)
    for node in nodes:
        print("  " + suggest(screen, node))
    print(f"Found {len(nodes)} elements on {app}. Report: {report}")
    return 0


def _devices(args: argparse.Namespace) -> int:
    from forge_agent.adb import connect, find_adb, list_devices
    from forge_agent.appium import server_status

    adb = find_adb()
    if adb is None:
        print(
            "adb was not found. Install Android platform-tools, or turn on ADB in BlueStacks "
            "(Settings > Advanced) and use its HD-Adb.exe."
        )
    else:
        if args.connect:
            print(connect(adb, args.connect))
        found = list_devices(adb)
        if not found:
            print(
                "No Android devices. For BlueStacks: forge-agent devices --connect 127.0.0.1:5555"
            )
        for d in found:
            state = "ready" if d.ready else d.state
            print(f"  {d.serial:<24} {state:<12} {d.model}")
    try:
        build = server_status(args.appium).get("build", {})
        version = build.get("version", "?") if isinstance(build, dict) else "?"
        print(f"Appium {version} is running at {args.appium}")
    except AppiumError as exc:
        print(f"Appium is not reachable ({exc}). Start it with: appium")
        return 1
    return 0 if adb else 1


def _suite(args: argparse.Namespace) -> int:
    out = _out_dir(args.out, f"suite-{args.tool}")
    result = run_suite(args.tool, args.dir, out, args.args)  # argparse drops the first --
    target = out / "forge-results.zip"
    count = pack_results(result, args.dir, target) if result.files else 0
    for note in result.skipped:
        print(f"Left out: {note}", file=sys.stderr)
    if not count:
        print(
            f"{args.tool} exited with {result.exit_code} and wrote no result files. "
            "Check the output above (did the build compile?).",
            file=sys.stderr,
        )
        return 2
    verdict = "passed" if result.exit_code == 0 else f"exited with {result.exit_code}"
    print(
        f"{args.tool} {verdict}. Packed {count} result file(s) into {target}. "
        "Import it in FORGE under Test runs > Java and Python test results."
    )
    return 0 if result.exit_code == 0 else 1


def _explore(args: argparse.Namespace) -> int:
    from forge_agent.explore import draft_cases, snapshot_page
    from forge_agent.report import write_explore_report

    check_url(args.url)
    out = _out_dir(args.out, "explore")
    driver = _driver(args)
    try:
        driver.page.goto(args.url, wait_until="domcontentloaded")
        snap = snapshot_page(driver.page)
        out.mkdir(parents=True, exist_ok=True)
        driver.screenshot(out / "page.png")
    finally:
        driver.close()
    cases = draft_cases(snap)
    report = write_explore_report(snap, cases, out)
    print(
        f"Found {len(snap.elements)} elements and drafted {len(cases)} test cases. Report: {report}"
    )
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
