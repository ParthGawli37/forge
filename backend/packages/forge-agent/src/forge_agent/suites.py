"""Run an existing Java or Python test suite and pack its results for FORGE (QA5, ADR 0038).

``forge-agent suite maven|gradle|pytest|robot`` runs the tool the project already uses, in the
project's folder and asks it for machine-readable results. With no arguments it runs ``test``
(Maven, Gradle) or ``.`` (Robot); arguments replace that default, so give the goal, task or path
with them (``suite maven test -Dtest=LoginTest``). Results by tool:

- Maven: Surefire and Failsafe write ``TEST-*.xml`` (JUnit 4/5 and TestNG alike).
- Gradle: ``build/test-results/**/TEST-*.xml``. The project's wrapper (gradlew) is preferred.
- pytest: ``--junitxml``.
- Robot Framework: ``output.xml`` (HTML log and report are skipped).

Only result files written by this run (newer than its start) are packed, so stale reports
from an earlier build never sneak in. The ZIP is what FORGE's "Java and Python test results"
import reads. Nothing is uploaded from here.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import time
import zipfile
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

TOOLS = ("maven", "gradle", "pytest", "robot")
MAX_FILE = 20 * 1024 * 1024
MAX_FILES = 2_000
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
        exe = str(wrapper) if wrapper.is_file() else _which("mvn")
        goals = [] if args else ["test"]
        return Plan(
            [exe, "-B", *goals, *args],
            ("**/target/surefire-reports/TEST-*.xml", "**/target/failsafe-reports/TEST-*.xml"),
        )
    if tool == "gradle":
        wrapper = project / ("gradlew.bat" if os.name == "nt" else "gradlew")
        exe = str(wrapper) if wrapper.is_file() else _which("gradle")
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


def _found(project: Path, patterns: tuple[str, ...], since: float) -> list[Path]:
    files: set[Path] = set()
    for pattern in patterns:
        candidates = [Path(pattern)] if Path(pattern).is_absolute() else project.glob(pattern)
        for path in candidates:
            if any(part in _SKIP_DIRS for part in path.parts):
                continue
            try:
                fresh = path.is_file() and path.stat().st_mtime >= since
            except OSError:
                continue
            if fresh:
                files.add(path)
            if len(files) > MAX_FILES:
                raise SuiteError(f"more than {MAX_FILES:,} result files; narrow the run")
    return sorted(files)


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
    since = time.time() - 2  # file systems round modification times
    code = (runner or _run)(the_plan.argv, project)
    files = _found(project, the_plan.patterns, since)
    return SuiteResult(exit_code=code, files=files)


def _run(argv: list[str], cwd: Path) -> int:
    print("$ " + subprocess.list2cmdline(argv), flush=True)
    try:
        return subprocess.run(argv, cwd=cwd, check=False).returncode  # noqa: S603 (tester's own command)
    except OSError as exc:
        raise SuiteError(f"couldn't start {argv[0]}: {exc}") from None


def pack_results(result: SuiteResult, project: Path, target: Path) -> int:
    """Write the result files into ``target`` and return how many went in. A file over 20 MB
    (FORGE's limit) is left out and named in ``result.skipped``."""
    count = 0
    used: set[str] = set()
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in result.files:
            if path.stat().st_size > MAX_FILE:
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
    return count
