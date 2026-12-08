"""Runs a scenario through a driver and records what happened, step by step.

Rules:
- Steps run in order. The first failing step fails the run and the remaining steps are marked
  skipped: a later step built on a failed one would only produce noise.
- Every step that runs gets a screenshot afterwards (on failure too, which is the useful one).
- Secret values are read from the environment just before typing and never stored.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path
from typing import Any

from forge_agent.driver import Driver, PageEvidence, StepFailed
from forge_agent.steps import MASK, Action, Scenario, ScenarioError, Step


class Status(StrEnum):
    PASSED = "passed"
    FAILED = "failed"
    SKIPPED = "skipped"


@dataclass(slots=True)
class StepResult:
    index: int
    description: str
    action: str
    status: Status
    duration_ms: int = 0
    found_by: str | None = None
    note: str | None = None
    error: str | None = None
    screenshot: str | None = None  # relative to the run folder
    location: str | None = None
    line: int | None = None


@dataclass(slots=True)
class RunResult:
    scenario: str
    driver: str
    started_at: str
    status: Status
    duration_ms: int
    steps: list[StepResult]
    evidence: PageEvidence = field(default_factory=PageEvidence)

    @property
    def counts(self) -> dict[str, int]:
        return {s.value: sum(1 for r in self.steps if r.status is s) for s in Status}

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["counts"] = self.counts
        data["status"] = self.status.value
        for step in data["steps"]:
            step["status"] = step["status"].value
        return data


ProgressCallback = Callable[[StepResult], None]


def run_scenario(
    scenario: Scenario,
    driver: Driver,
    out_dir: Path,
    *,
    env: dict[str, str] | None = None,
    on_step: ProgressCallback | None = None,
) -> RunResult:
    shots = out_dir / "shots"
    shots.mkdir(parents=True, exist_ok=True)
    started = datetime.now(UTC)
    t0 = time.monotonic()
    results: list[StepResult] = []
    failed = False
    secrets: set[str] = set()

    for index, step in enumerate(scenario.steps, start=1):
        result = StepResult(
            index=index,
            description=step.describe(),
            action=step.action.value,
            status=Status.SKIPPED,
            line=step.line,
        )
        if not failed:
            failed = not _run_step(step, driver, result, shots, env, secrets)
        _scrub_result(result, secrets)  # before on_step prints it
        results.append(result)
        if on_step:
            on_step(result)

    evidence = driver.evidence()
    # Pages can echo what was typed into console messages and errors; scrub every value that
    # was masked anywhere before it reaches a report.
    for bucket in (evidence.console_errors, evidence.failed_requests, evidence.page_errors):
        bucket[:] = [_scrub(item, secrets)[:500] for item in bucket]
    for r in results:  # a value recorded as secret later can appear in earlier steps
        _scrub_result(r, secrets)
        if r.error:  # shortened only after scrubbing: a cut secret would leave a fragment
            r.error = (r.error.strip().splitlines() or [""])[0][:500]
    return RunResult(
        scenario=scenario.name,
        driver=driver.name,
        started_at=started.isoformat(timespec="seconds"),
        status=Status.FAILED if failed else Status.PASSED,
        duration_ms=int((time.monotonic() - t0) * 1000),
        steps=results,
        evidence=evidence,
    )


def _scrub_result(result: StepResult, secrets: set[str]) -> None:
    """Every text field of a step that could carry what the page echoed or the tester typed."""
    result.description = _scrub(result.description, secrets)
    result.error = _scrub(result.error, secrets) if result.error else result.error
    result.note = _scrub(result.note, secrets) if result.note else result.note
    result.location = _scrub(result.location, secrets) if result.location else result.location


def _scrub(text: str, secrets: set[str]) -> str:
    for secret in sorted(secrets, key=len, reverse=True):
        text = text.replace(secret, MASK)
    return text


def _run_step(
    step: Step,
    driver: Driver,
    result: StepResult,
    shots: Path,
    env: dict[str, str] | None,
    secrets: set[str],
) -> bool:
    t0 = time.monotonic()
    ok = True
    value: str | None = None
    try:
        value = step.resolved_value(env)
        if step.hides_value and value:
            secrets.add(value)
        outcome = driver.perform(step, value)
        result.status = Status.PASSED
        result.found_by = outcome.found_by
        result.note = outcome.note
        if outcome.sensitive:
            if value:
                secrets.add(value)
        elif not step.hides_value:
            result.description = step.describe(reveal=True)  # the driver saw a normal field
    except (StepFailed, ScenarioError) as exc:
        if isinstance(exc, StepFailed) and exc.sensitive and value:
            secrets.add(value)  # it may be on screen now: keep it out of the failure evidence
        ok = False
        result.status = Status.FAILED
        result.error = _redact(str(exc), step, env)
    except Exception as exc:  # a driver crash is a failed step, never a crashed agent
        ok = False
        result.status = Status.FAILED
        result.error = _redact(f"{exc.__class__.__name__}: {exc}", step, env)
    result.duration_ms = int((time.monotonic() - t0) * 1000)

    name = f"{result.index:02d}-{step.action.value}.png"
    try:
        if driver.screenshot(shots / name, frozenset(secrets)):
            result.screenshot = f"shots/{name}"
        else:
            result.note = (result.note + "; " if result.note else "") + (
                "screenshot withheld: a secret was on screen and could not be hidden"
            )
    except Exception:  # a page that cannot be captured must not hide the step's own result
        result.screenshot = None
    try:
        result.location = driver.current_location()
    except Exception:
        result.location = None
    return ok


def _redact(text: str, step: Step, env: dict[str, str] | None) -> str:
    """Error text from a driver can echo what was typed. Never let a secret through."""
    if step.hides_value and step.action is Action.FILL:
        try:
            secret = step.resolved_value(env)
        except ScenarioError:
            return text
        if secret:
            text = text.replace(secret, MASK)
    return text
