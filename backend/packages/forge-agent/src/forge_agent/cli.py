"""``forge-agent``: run scenarios in a live browser, explore pages, check scenario files.
``pack`` zips run folders for FORGE's import.

Exit codes: 0 passed, 1 a step failed, 2 the scenario or the command is wrong.
"""

from __future__ import annotations

import argparse
import sys
from datetime import datetime
from pathlib import Path

from forge_agent import __version__
from forge_agent.browser import BROWSERS, BrowserDriver
from forge_agent.language import load_scenario
from forge_agent.pack import PackError, pack
from forge_agent.runner import StepResult, run_scenario
from forge_agent.steps import ScenarioError, check_url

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


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="forge-agent", description=__doc__)
    parser.add_argument("--version", action="version", version=f"forge-agent {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    run = sub.add_parser("run", help="run a scenario file in a live browser")
    run.add_argument("scenario", type=Path)
    _browser_args(run)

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
    extra = f"  ({r.error})" if r.error else ""
    print(f"  {_MARK[r.status.value]}  {r.index:02d}  {r.description}{extra}", flush=True)


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        if args.command == "check":
            scenario = load_scenario(args.scenario)
            print(f"OK: '{scenario.name}' has {len(scenario.steps)} steps")
            for i, step in enumerate(scenario.steps, start=1):
                print(f"  {i:02d}  {step.describe()}")
            return 0
        if args.command == "run":
            return _run(args)
        if args.command == "pack":
            count = pack(args.folders, args.output)
            print(f"Packed {count} run(s) into {args.output}. Import it in FORGE under Test runs.")
            return 0
        return _explore(args)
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


def _run(args: argparse.Namespace) -> int:
    from forge_agent.report import write_run_report

    scenario = load_scenario(args.scenario)
    out = _out_dir(args.out, "run")
    print(f"Running '{scenario.name}' in {args.browser} ({len(scenario.steps)} steps)")
    driver = _driver(args)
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
