"""Run an existing Java or Python test suite and pack its results for FORGE (QA5, ADR 0038).

``forge-agent suite maven|gradle|pytest|robot`` runs the tool the project already uses, in the
project's folder and asks it for machine-readable results. With no arguments it runs ``test``
(Maven, Gradle) or ``.`` (Robot); arguments replace that default, so give the goal, task or path
with them (``suite maven test -Dtest=LoginTest``). Results by tool:

- Maven: Surefire and Failsafe write ``TEST-*.xml`` (JUnit 4/5 and TestNG alike).
- Gradle: ``build/test-results/**/TEST-*.xml``. The project's wrapper (gradlew) is preferred.
- pytest: ``--junitxml``.
- Robot Framework: ``output.xml`` (HTML log and report are skipped).

Only result files this run wrote (new, or changed since just before it started) are packed,
so stale reports from an earlier build never sneak in. The ZIP is what FORGE's "Java and
Python test results" import reads. Nothing is uploaded from here.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import zipfile
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

TOOLS = ("maven", "gradle", "pytest", "robot")
MAX_FILE = 20 * 1024 * 1024  # FORGE's limits for one upload (testforge/xunit/report.py)
MAX_FILES = 2_000
MAX_UNPACKED = 100 * 1024 * 1024
MAX_UPLOAD = 20 * 1024 * 1024
_SKIP_DIRS = {".git", "node_modules", ".venv", "venv", "__pycache__", ".gradle", ".idea"}


class SuiteError(ValueError):
    """The suite can't be run or its results can't be found; the message says why."""


@dataclass(frozen=True)
class Plan:
    argv: list[str]
    patterns: tuple[str, ...]  # globs relative to the project folder


@dataclass
class SuiteResult:
    exit_code: int
    files: list[Path] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)


def _which(name: str) -> str:
    found = shutil.which(name)
    if found is None:
        raise SuiteError(f"{name} isn't installed or isn't on PATH")
    return found


def plan(tool: str, project: Path, results: Path, extra: Sequence[str]) -> Plan:
    """The command to run and where its results land. ``results`` is a folder this run owns."""
    args = list(extra)
    if tool == "maven":
        wrapper = project / ("mvnw.cmd" if os.name == "nt" else "mvnw")
        exe = str(wrapper.resolve()) if wrapper.is_file() else _which("mvn")
        goals = [] if args else ["test"]
        return Plan(
            [exe, "-B", *goals, *args],
            ("**/target/surefire-reports/TEST-*.xml", "**/target/failsafe-reports/TEST-*.xml"),
        )
    if tool == "gradle":
        wrapper = project / ("gradlew.bat" if os.name == "nt" else "gradlew")
        exe = str(wrapper.resolve()) if wrapper.is_file() else _which("gradle")
        tasks = [] if args else ["test"]
        return Plan([exe, *tasks, *args], ("**/build/test-results/**/TEST-*.xml",))
    if tool == "pytest":
        report = results / "pytest-junit.xml"
        return Plan([_which("pytest"), f"--junitxml={report}", *args], (str(report),))
    if tool == "robot":
        targets = [] if args else ["."]
        return Plan(
            [
                _which("robot"),
                "--outputdir",
                str(results),
                "--output",
                "output.xml",
                "--log",
                "NONE",
                "--report",
                "NONE",
                *args,
                *targets,
            ],
            (str(results / "output.xml"),),
        )
    raise SuiteError(f"unknown tool {tool!r}; use one of {', '.join(TOOLS)}")


Stamp = tuple[int, int]  # modification time in ns, size


def _matches(project: Path, patterns: tuple[str, ...]) -> dict[Path, Stamp]:
    """Every result file the patterns name now, with its modification time and size."""
    found: dict[Path, Stamp] = {}
    for pattern in patterns:
        candidates = [Path(pattern)] if Path(pattern).is_absolute() else project.glob(pattern)
        for path in candidates:
            if any(part in _SKIP_DIRS for part in path.parts):
                continue
            try:
                if not path.is_file():
                    continue
                info = path.stat()
            except OSError:
                continue
            found[path] = (info.st_mtime_ns, info.st_size)
            if len(found) > MAX_FILES:
                raise SuiteError(f"more than {MAX_FILES:,} result files; narrow the run")
    return found


def _fresh(before: dict[Path, Stamp], after: dict[Path, Stamp]) -> list[Path]:
    """Files this run wrote: new ones, and old ones whose time or size changed. A report left
    by an earlier build is unchanged, however recently it was written, so it stays out."""
    return sorted(p for p, stamp in after.items() if before.get(p) != stamp)


def run_suite(
    tool: str,
    project: Path,
    results: Path,
    extra: Sequence[str],
    *,
    runner: Callable[[list[str], Path], int] | None = None,
) -> SuiteResult:
    """Run the suite in ``project`` and return its exit code and fresh result files."""
    if not project.is_dir():
        raise SuiteError(f"{project} is not a folder")
    results.mkdir(parents=True, exist_ok=True)
    the_plan = plan(tool, project, results.resolve(), extra)
    before = _matches(project, the_plan.patterns)
    code = (runner or _run)(the_plan.argv, project)
    files = _fresh(before, _matches(project, the_plan.patterns))
    return SuiteResult(exit_code=code, files=files)


def _run(argv: list[str], cwd: Path) -> int:
    print("$ " + subprocess.list2cmdline(argv), flush=True)
    try:
        return subprocess.run(argv, cwd=cwd, check=False).returncode  # noqa: S603 (tester's own command)
    except OSError as exc:
        raise SuiteError(f"couldn't start {argv[0]}: {exc}") from None


def pack_results(result: SuiteResult, project: Path, target: Path) -> int:
    """Write the result files into ``target`` and return how many went in. A file over 20 MB
    (FORGE's limit) is left out and named in ``result.skipped``. A package FORGE would refuse
    as a whole (over 100 MB of XML, or a ZIP over 20 MB) is an error, not a success."""
    sizes = []
    for p in result.files:
        try:
            sz = p.stat().st_size
        except OSError:
            result.skipped.append(f"{p.name} could not be accessed")
            continue
        if sz <= MAX_FILE:
            sizes.append(sz)
    if sum(sizes) > MAX_UNPACKED:
        raise SuiteError(
            "the result files add up to more than 100 MB, more than FORGE takes in one import; "
            "run part of the suite (a module, a tag or a test pattern) at a time"
        )
    count = 0
    used: set[str] = set()
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in result.files:
            try:
                sz = path.stat().st_size
            except OSError:
                result.skipped.append(f"{path.name} could not be accessed")
                continue
            if sz > MAX_FILE:
                result.skipped.append(f"{path.name} is larger than 20 MB")
                continue
            try:
                name = path.resolve().relative_to(project.resolve()).as_posix()
            except ValueError:
                name = path.name
            base, n = name, 2
            while name in used:
                name, n = f"{n}-{base}", n + 1
            used.add(name)
            archive.write(path, name)
            count += 1
    if target.stat().st_size > MAX_UPLOAD:
        target.unlink()
        raise SuiteError(
            "the packed results are over 20 MB, more than FORGE takes in one import; "
            "run part of the suite at a time"
        )
    return count
