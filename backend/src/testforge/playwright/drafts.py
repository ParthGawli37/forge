"""Failure signatures, grouping and draft defect text: FORGE's deterministic triage of a run.

One draft per distinct failure, not one per failing test: a broken login page that fails 40
tests in 3 browsers is one draft. A signature is the first error line with volatile parts
(numbers, long strings, ids, timestamps, query strings) normalised, plus file:line, hashed.
"""

import hashlib
import re
from collections.abc import Sequence
from dataclasses import dataclass

from testforge.models import DefectSeverity, Priority
from testforge.playwright.report import ParsedTest

MAX_DRAFTS = 50
MAX_TITLE = 120
IMPORTANT_TAGS = frozenset({"critical", "smoke"})  # Playwright reports tags without "@"
_NORMALISERS = (
    (re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b", re.I), "<id>"),
    (re.compile(r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(:\d{2}(\.\d+)?)?(Z|[+-]\d{2}:?\d{2})?"), "<time>"),  # noqa: E501
    (re.compile(r"\b0x[0-9a-f]+\b|\b[0-9a-f]{12,}\b", re.I), "<hex>"),
    (re.compile(r"(https?://[^\s?'\"]+)\?[^\s'\"]*"), r"\1"),
    (re.compile(r"(['\"`])[^'\"`]{41,}\1"), "<str>"),
    (re.compile(r"\d+(\.\d+)?"), "<n>"),
)  # fmt: skip


def first_line(message: str) -> str:
    for line in message.splitlines():
        if line.strip():
            return line.strip()
    return ""


def normalise(message: str) -> str:
    """Idempotent: normalising a normalised line changes nothing."""
    line = first_line(message)
    for pattern, replacement in _NORMALISERS:
        line = pattern.sub(replacement, line)
    return re.sub(r"\s+", " ", line).strip()


def signature(test: ParsedTest) -> str:
    error_line = normalise(test.error.message if test.error else "")
    where = (test.error.location if test.error and test.error.location else "") or test.file
    return hashlib.sha1(f"{error_line}|{where}".encode(), usedforsecurity=False).hexdigest()[:16]


def error_kind(message: str, final_status: str) -> str:
    """Timeout, Navigation, Assertion or Error, from the first error line (expect() wins)."""
    line = first_line(message).lower()
    text = message.lower()
    if "expect(" in line or "assertionerror" in line or " should " in f" {line} ":
        return "Assertion"  # also Java/Python AssertionError and Robot "... should ..." (QA5)
    if final_status == "timedOut" or "timeout" in line or "timed out" in line:
        return "Timeout"
    if "net::" in text or "navigation" in line or "page.goto" in line:
        return "Navigation"
    if "expected" in text or "tohave" in text or "tobe" in text:
        return "Assertion"
    return "Error"


@dataclass(frozen=True)
class FailureGroup:
    signature: str
    tests: list[ParsedTest]

    @property
    def first(self) -> ParsedTest:
        return self.tests[0]

    @property
    def location(self) -> str:
        error = self.first.error
        return error.location if error and error.location else self.first.file


def group_failures(tests: Sequence[ParsedTest]) -> list[FailureGroup]:
    """Failures grouped by signature, biggest group first (ties keep report order)."""
    groups: dict[str, list[ParsedTest]] = {}
    for test in tests:
        if test.is_failure:
            groups.setdefault(signature(test), []).append(test)
    ordered = sorted(groups.items(), key=lambda kv: -len(kv[1]))
    return [FailureGroup(sig, members) for sig, members in ordered]


@dataclass(frozen=True)
class DraftText:
    title: str
    severity: DefectSeverity
    priority: Priority
    steps_to_reproduce: str
    expected_result: str
    actual_result: str
    description: str


def _cap(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def rerun_hint(tool: str, test: ParsedTest) -> str:
    """How to run the failing test again, for the tool that produced the report."""
    name = test.spec_title
    if tool == "Playwright":
        return (
            f"Run: npx playwright test {test.file}"
            + (f":{test.line}" if test.line else "")
            + (f" --project={test.project}" if test.project else "")
        )
    if tool == "Robot Framework" or test.file.lower().endswith(".robot"):  # also in a mixed ZIP
        return f'Run: robot --test "{name}" {test.file}'
    owner = test.title_path[-2] if len(test.title_path) > 1 else test.file
    where = test.error.location if test.error else ""
    python = (
        test.file.endswith(".py")
        or where.split(":", 1)[0].endswith(".py")
        or any(part.startswith("test_") for part in owner.replace("/", ".").split("."))
    )
    if python:
        return f'Run: pytest -k "{name}"'
    method = name.split("(", 1)[0].split("[", 1)[0]
    return (
        f"Run: mvn test -Dtest={owner}#{method} (Maven) "
        f"or gradle test --tests '{owner}.{method}' (Gradle)"
    )


def draft_for(
    group: FailureGroup,
    *,
    run_name: str,
    environment: str,
    version: str,
    tool: str = "Playwright",
) -> DraftText:
    first = group.first
    message = first.error.message if first.error else ""
    kind = error_kind(message, first.final_status)
    specs = {t.title_path for t in group.tests}
    file_name = first.file.replace("\\", "/").rsplit("/", 1)[-1]
    if len(specs) == 1:
        title = f"[{kind}] {first.spec_title} ({file_name})"
    else:
        title = f"[{kind}] {len(specs)} tests fail at {group.location}"
    important = any(set(t.tags) & IMPORTANT_TAGS for t in group.tests)
    severity = DefectSeverity.MAJOR if len(group.tests) >= 5 or important else DefectSeverity.MINOR
    browsers = sorted({t.project for t in group.tests if t.project})
    affected = [
        f"- {' > '.join(t.title_path)}" + (f" [{t.project}]" if t.project else "")
        for t in group.tests[:20]
    ]
    if len(group.tests) > 20:
        affected.append(f"- … and {len(group.tests) - 20} more")
    excerpt = "\n".join(message.splitlines()[:20])
    attachments = [a["path"] for t in group.tests[:5] for a in t.attachments][:10]
    lines = [
        f"Grouped {len(group.tests)} failure(s) with the same error at {group.location}.",
        f'Imported from {tool}{" " + version if version else ""} run "{run_name}"'
        + (f" on {environment}" if environment else "")
        + ".",
        "",
        "Affected tests:",
        *affected,
        "",
    ]
    if tool == "Playwright":
        lines.append(f"Browsers: {', '.join(browsers) if browsers else 'not given'}")
    if first.error and first.error.snippet:
        heading = "Code at the failure:" if tool == "Playwright" else "Where it failed:"
        lines += ["", heading, first.error.snippet]
    if attachments:
        lines += ["", "Attachments on the machine that ran the tests:", *attachments]
    return DraftText(
        title=_cap(title, MAX_TITLE),
        severity=severity,
        priority=Priority.HIGH if important else Priority.MEDIUM,
        steps_to_reproduce=rerun_hint(tool, first),
        expected_result=f"{first.spec_title} passes.",
        actual_result=excerpt or f"The test ended as {first.final_status}.",
        description="\n".join(lines)[:20_000],
    )


def global_error_draft(errors: Sequence[str], *, version: str) -> DraftText:
    """A report with no tests and a global error (for example a config error) becomes one draft."""
    excerpt = "\n".join("\n".join(e.splitlines()[:10]) for e in errors[:3])
    return DraftText(
        title="[Error] The test suite failed to start",
        severity=DefectSeverity.MAJOR,
        priority=Priority.HIGH,
        steps_to_reproduce="Run: npx playwright test",
        expected_result="The suite starts and runs its tests.",
        actual_result=excerpt,
        description=f"Playwright {version} reported no tests and {len(errors)} global error(s).",
    )
