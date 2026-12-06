"""Flaky test detection as pure functions over a test's execution history (ADR 0029).

A test is flaky when its outcome changes while the code under test does not. Stored runs give
three kinds of evidence, each turned into a signal between 0 and 1:

- **Retry signal:** the share of executions that failed first and passed on a retry (Playwright
  reports these as "flaky"). Strongest evidence: same code, same machine, two outcomes.
- **Same-build signal:** among builds with two or more executions, the share where the test
  both passed and failed.
- **Flip signal:** pass/fail changes in the ordered history beyond the first one. One change is
  a regression or a fix, not flakiness, so it is not counted: PPPPFFFF scores 0, PFPFPF scores 1.

The score is the noisy-OR of the three signals, 100 * (1 - (1-r)(1-b)(1-f)): any one strong
signal is enough, and agreeing signals add up without passing 100. Verdicts, confidence, likely
causes and the recommended action come from fixed rules, so every number can be explained and
checked by hand. Nothing here is estimated by a model.
"""

from collections import Counter, defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from itertools import pairwise
from typing import Literal

from testforge.playwright.drafts import error_kind, first_line

WINDOW = 30  # most recent executions scored per test
TIMELINE = 20  # most recent executions returned as evidence
MIN_EXECUTIONS = 3  # fewer than this, and no retry evidence: not enough history
FLAKY_SCORE = 40
SUSPECT_SCORE = 15
FAILING_RATE = 0.8

Verdict = Literal["flaky", "suspect", "failing", "stable", "insufficient"]
Confidence = Literal["low", "medium", "high"]
Action = Literal["quarantine", "investigate", "monitor", "fix", "none"]
_VERDICT_ORDER: dict[str, int] = {"flaky": 0, "suspect": 1, "failing": 2, "stable": 3}


@dataclass(frozen=True)
class Execution:
    """One executed result (passed or failed) of one test in one run."""

    key: str  # identity of the test across runs
    title: str
    browser: str
    location: str
    test_case_id: str | None
    passed: bool
    retried_pass: bool  # failed first, passed on a retry
    run_id: str
    run_name: str
    build: str
    at: datetime
    error: str = ""  # failure message, first lines only
    signature: str | None = None
    family: str = ""  # same test in other browsers shares a family (Playwright test id)


@dataclass(frozen=True)
class TimelinePoint:
    run_id: str
    run_name: str
    build: str
    at: datetime
    outcome: Literal["passed", "failed", "retried"]


@dataclass(frozen=True)
class Recommendation:
    action: Action
    text: str


@dataclass(frozen=True)
class Finding:
    key: str
    title: str
    browser: str
    location: str
    test_case_id: str | None
    score: int
    verdict: Verdict
    confidence: Confidence
    executions: int
    passes: int
    failures: int
    retried_passes: int
    transitions: int
    conflicting_builds: int
    flip_signal: float
    retry_signal: float
    build_signal: float
    reasons: list[str]
    hints: list[str]
    recommendation: Recommendation
    timeline: list[TimelinePoint]
    last_at: datetime


@dataclass(frozen=True)
class FlakinessSummary:
    analysed: int
    counts: dict[str, int]
    findings: list[Finding] = field(default_factory=list)  # flaky, suspect, failing; worst first


def _plural(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


def transitions(outcomes: Sequence[bool]) -> int:
    return sum(1 for a, b in pairwise(outcomes) if a != b)


def flip_signal(outcomes: Sequence[bool]) -> float:
    """Changes beyond the first, over the changes possible beyond the first."""
    if len(outcomes) < 3:
        return 0.0
    return max(0, transitions(outcomes) - 1) / (len(outcomes) - 2)


def build_conflicts(history: Sequence[Execution]) -> tuple[int, int]:
    """(builds with both outcomes, builds with two or more executions). Unlabelled runs skipped."""
    by_build: dict[str, set[bool]] = defaultdict(set)
    sizes: Counter[str] = Counter()
    for e in history:
        if e.build:
            by_build[e.build].add(e.passed)
            sizes[e.build] += 1
    repeated = [b for b, n in sizes.items() if n >= 2]
    return sum(1 for b in repeated if len(by_build[b]) == 2), len(repeated)


def noisy_or(*signals: float) -> int:
    miss = 1.0
    for s in signals:
        miss *= 1.0 - min(1.0, max(0.0, s))
    return round(100 * (1.0 - miss))


def confidence(executions: int) -> Confidence:
    if executions >= 10:
        return "high"
    if executions >= 5:
        return "medium"
    return "low"


def _hints(history: Sequence[Execution], siblings_stable: list[str]) -> list[str]:
    """Likely causes from fixed rules over failure messages, signatures and browsers."""
    hints: list[str] = []
    failures = [e for e in history if not e.passed]
    kinds = Counter(error_kind(e.error, "") for e in failures if e.error.strip())
    if kinds:
        kind, n = kinds.most_common(1)[0]
        if n * 2 > sum(kinds.values()):
            hints.append(
                {
                    "Timeout": "Most failures are timeouts: wait for a condition (an element, "
                    "a response) instead of a fixed time, and check slow test data or services.",
                    "Navigation": "Most failures are navigation or network errors: check the "
                    "test environment's stability and stub third-party calls.",
                    "Assertion": "Most failures are assertions on changing values: look for "
                    "unstable test data, dates, random values or unsorted lists.",
                    "Error": "Failures raise errors in the test itself: check setup and "
                    "teardown, and data shared with other tests.",
                }[kind]
            )
    signatures = {e.signature for e in failures if e.signature}
    if len(signatures) >= 2:
        hints.append(
            f"It fails in {len(signatures)} different ways: suspect shared state or test order "
            "rather than one broken check."
        )
    if any(e.retried_pass for e in history):
        hints.append(
            "It passes when retried: the first attempt races something (setup, data, an "
            "animation). Retries hide this; they do not fix it."
        )
    if siblings_stable:
        hints.append(
            f"It is stable in {', '.join(sorted(siblings_stable))}: look for a browser- or "
            "device-specific cause such as viewport, timing or rendering."
        )
    return hints


def _recommend(verdict: Verdict, conf: Confidence, score: int) -> Recommendation:
    # Quarantine needs enough history: one bad night is a reason to look, not to pull a test.
    if verdict == "flaky" and (conf == "high" or (conf == "medium" and score >= 70)):
        return Recommendation(
            "quarantine",
            "Take it out of the release gate for now, track it as a defect with an owner, and "
            "fix the root cause soon. Keep running it so the history shows when it is fixed.",
        )
    if verdict == "flaky":
        return Recommendation(
            "investigate",
            "Confirm it: run it 10 or more times in isolation and in the full suite, then fix "
            "the cause before the next release.",
        )
    if verdict == "suspect":
        return Recommendation(
            "monitor", "Keep an eye on it; more runs will confirm or clear the suspicion."
        )
    if verdict == "failing":
        return Recommendation(
            "fix",
            "It fails consistently, so it is not flaky: treat it as a real defect or a broken "
            "test and fix it.",
        )
    return Recommendation("none", "")


def analyse(history: Sequence[Execution], siblings_stable: list[str] | None = None) -> Finding:
    """Score one test. ``history`` is every execution of the test, in any order."""
    ordered = sorted(history, key=lambda e: (e.at, e.run_id))[-WINDOW:]
    if not ordered:
        raise ValueError("a test needs at least one execution")
    latest = ordered[-1]
    outcomes = [e.passed for e in ordered]
    n = len(ordered)
    passes = sum(outcomes)
    retried = sum(1 for e in ordered if e.retried_pass)
    changes = transitions(outcomes)
    conflicts, repeated = build_conflicts(ordered)
    flip = flip_signal(outcomes)
    retry = retried / n
    build = conflicts / repeated if repeated else 0.0
    score = noisy_or(retry, build, flip)

    verdict: Verdict
    if n < MIN_EXECUTIONS and not retried:
        verdict = "insufficient"
    elif score >= FLAKY_SCORE:
        verdict = "flaky"
    elif score >= SUSPECT_SCORE:
        verdict = "suspect"
    elif (n - passes) / n >= FAILING_RATE and not latest.passed:
        verdict = "failing"
    else:
        verdict = "stable"
    conf = confidence(n)

    reasons: list[str] = []
    if retried:
        reasons.append(f"Passed only on a retry in {retried} of {_plural(n, 'run')}.")
    if conflicts:
        reasons.append(
            f"Both passed and failed within the same build in {conflicts} of "
            f"{_plural(repeated, 'build')} run more than once."
        )
    if changes:
        reasons.append(f"Outcome changed {_plural(changes, 'time')} in {_plural(n, 'run')}.")
    if changes == 1 and not retried and not conflicts:
        reasons.append("A single change looks like a regression or a fix, not flakiness.")
    if verdict == "failing":
        reasons.append(f"Failed {n - passes} of {_plural(n, 'run')}, including the latest.")
    if verdict == "insufficient":
        reasons.append(f"Only {_plural(n, 'run')} so far; {MIN_EXECUTIONS} are needed.")

    hints = _hints(ordered, siblings_stable or []) if verdict in ("flaky", "suspect") else []
    return Finding(
        key=latest.key,
        title=latest.title,
        browser=latest.browser,
        location=latest.location,
        test_case_id=latest.test_case_id,
        score=score,
        verdict=verdict,
        confidence=conf,
        executions=n,
        passes=passes,
        failures=n - passes,
        retried_passes=retried,
        transitions=changes,
        conflicting_builds=conflicts,
        flip_signal=round(flip, 4),
        retry_signal=round(retry, 4),
        build_signal=round(build, 4),
        reasons=reasons,
        hints=hints,
        recommendation=_recommend(verdict, conf, score),
        timeline=[
            TimelinePoint(
                e.run_id,
                e.run_name,
                e.build,
                e.at,
                "retried" if e.retried_pass else ("passed" if e.passed else "failed"),
            )
            for e in ordered[-TIMELINE:]
        ],
        last_at=latest.at,
    )


def detect(executions: Iterable[Execution]) -> FlakinessSummary:
    """Group executions by test, score each, and return the findings worst first."""
    by_key: dict[str, list[Execution]] = defaultdict(list)
    for e in executions:
        by_key[e.key].append(e)
    first_pass = {key: analyse(history) for key, history in by_key.items()}
    # A test flaky in one browser but stable in its other browsers points at the browser.
    family_of = {key: history[0].family for key, history in by_key.items()}
    stable_in: dict[str, list[str]] = defaultdict(list)
    for key, f in first_pass.items():
        if family_of[key] and f.verdict == "stable" and f.browser:
            stable_in[family_of[key]].append(f.browser)
    findings: list[Finding] = []
    for key, f in first_pass.items():
        if f.verdict in ("flaky", "suspect"):
            others = [b for b in stable_in.get(family_of[key], []) if b != f.browser]
            if others:
                f = analyse(by_key[key], others)
        findings.append(f)
    counts = Counter(f.verdict for f in findings)
    shown = sorted(
        (f for f in findings if f.verdict in ("flaky", "suspect", "failing")),
        key=lambda f: (_VERDICT_ORDER[f.verdict], -f.score, f.title, f.browser),
    )
    return FlakinessSummary(
        analysed=len(findings),
        counts={
            v: counts.get(v, 0) for v in ("flaky", "suspect", "failing", "stable", "insufficient")
        },
        findings=shown,
    )


def error_excerpt(message: str) -> str:
    """First line of a failure message, for hints; never the whole log."""
    return first_line(message)[:300]
