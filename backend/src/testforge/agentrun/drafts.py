"""Failure signatures and draft defect text for forge-agent runs.

A run stops at its first failing step, so a failure is identified by the scenario, the step
that failed and its normalised error (numbers, ids, times and query strings removed, as for
Playwright). The same scenario failing the same way in a later upload is not drafted again.
"""

import hashlib
import re

from testforge.agentrun.report import AgentRun
from testforge.models import DefectSeverity, Priority
from testforge.playwright.drafts import _NORMALISERS, DraftText, first_line, normalise

MAX_TITLE = 120
_ASSERTIONS = frozenset(
    {"expect_text", "expect_no_text", "expect_visible", "expect_url", "expect_title"}
)


# Ids, times, hex and long strings are run-specific; plain numbers in a step ("Stage 2",
# "TXN-502") are part of what the step is, so unlike Playwright's rule they stay.
_VOLATILE = _NORMALISERS[:-1]


def normalise_step(text: str) -> str:
    line = first_line(text)
    for pattern, replacement in _VOLATILE:
        line = pattern.sub(replacement, line)
    return re.sub(r"\s+", " ", line).strip()


def signature(run: AgentRun) -> str | None:
    step = run.failed_step
    if step is None:
        return None
    # Digits identify a step ("Stage 2"); in an error they are runtime values ("matches 3").
    parts = (
        run.scenario.lower(),
        step.action,
        normalise_step(step.description),
        normalise(step.error),
    )
    key = "agent|" + "|".join(parts)
    return hashlib.sha1(key.encode(), usedforsecurity=False).hexdigest()[:16]


def _cap(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def kind(run: AgentRun) -> str:
    step = run.failed_step
    if step is None:
        return "Error"
    error = step.error.lower()
    if step.action in _ASSERTIONS:
        return "Assertion"
    if step.action in ("open", "launch"):  # a page, or an Android app (QA4)
        return "Navigation"
    if "could not find" in error:
        return "Element not found"
    if "visible elements by" in error:
        return "Ambiguous element"
    if "timeout" in error or "timed out" in error:
        return "Timeout"
    return "Error"


def evidence_log(run: AgentRun) -> str:
    """Console errors, page errors and failed requests seen during the run, as a short log."""
    parts: list[str] = []
    for heading, items in (
        ("Page errors", run.page_errors),
        ("Console errors", run.console_errors),
        ("Failed requests", run.failed_requests),
    ):
        if items:
            parts += [f"{heading}:", *(f"- {i}" for i in items), ""]
    return "\n".join(parts).strip()


def draft_for(run: AgentRun, *, run_name: str, environment: str) -> DraftText:
    """Draft defect text for a failed run."""
    step = run.failed_step
    if step is None:
        raise ValueError("Only a failed run gets a draft defect.")
    reached = [s for s in run.steps if s.index <= step.index]
    reproduce = "\n".join(f"{n}. {s.description}" for n, s in enumerate(reached, 1))
    lines = [
        f'forge-agent ran the scenario "{run.scenario}" in {run.driver or "a browser"}'
        + (f" on {environment}" if environment else "")
        + f' (imported run "{run_name}").',
        f"Step {step.index} of {len(run.steps)} failed: {step.description}",
    ]
    if step.location:
        lines.append(f"Page: {step.location}")
    log = evidence_log(run)
    if log:
        lines += ["", log]
    return DraftText(
        title=_cap(f"[{kind(run)}] {run.scenario}: {step.description}", MAX_TITLE),
        description="\n".join(lines)[:20_000],
        steps_to_reproduce=reproduce[:20_000],
        expected_result=f"Step {step.index} succeeds: {step.description}"[:5000],
        actual_result=(step.error or "The step failed without a message.")[:5000],
        severity=DefectSeverity.MAJOR if step.action in _ASSERTIONS else DefectSeverity.MINOR,
        priority=Priority.MEDIUM,
    )
