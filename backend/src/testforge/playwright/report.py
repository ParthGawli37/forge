"""Parse a Playwright JSON report (``--reporter=json``) into one flat row per test per project.

Only the fields TESTFORGE uses are read; unknown fields are ignored so newer Playwright versions
keep working. Shape checked against ``JSONReport`` in playwright's types/testReporter.d.ts
(1.65.2). The raw file is never stored: only the parsed rows and the file's SHA-256 (D2).
"""

import hashlib
import json
import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

MAX_BYTES = 20 * 1024 * 1024
MAX_DEPTH = 64
MAX_TESTS = 20_000
MAX_MESSAGE = 8 * 1024
MAX_STACK = 16 * 1024
_ANSI = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]")
_SECRETS = (
    (re.compile(r"(?i)\b(bearer)\s+[a-z0-9._~+/=-]{8,}"), r"\1 [redacted]"),
    (re.compile(r"\b(sk|pk|rk)-[A-Za-z0-9_-]{12,}"), "[redacted key]"),
    (re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}"), "[redacted token]"),
    (re.compile(r"(?i)\b(password|passwd|pwd|secret|token|api[_-]?key)(\s*[=:]\s*)\S+"),
     r"\1\2[redacted]"),
)  # fmt: skip


class ReportError(ValueError):
    """The upload isn't a Playwright JSON report we can read; the message says why."""


@dataclass(frozen=True)
class ErrorInfo:
    message: str
    stack: str = ""
    snippet: str = ""
    location: str = ""  # file:line from errorLocation


@dataclass(frozen=True)
class ParsedTest:
    external_id: str
    title_path: tuple[str, ...]  # file, describe blocks..., spec title
    file: str
    line: int | None
    project: str  # browser project name
    tags: tuple[str, ...]
    outcome: str  # expected, unexpected, flaky, skipped
    expected_status: str
    final_status: str  # passed, failed, timedOut, skipped, interrupted
    retries: int
    duration_ms: int
    error: ErrorInfo | None
    attachments: tuple[dict[str, str], ...]

    @property
    def spec_title(self) -> str:
        return self.title_path[-1] if self.title_path else "(untitled)"

    @property
    def is_failure(self) -> bool:
        """A real failure: unexpected outcome on the final attempt (test.fail() passes are not)."""
        return self.outcome == "unexpected" and self.final_status in {
            "failed",
            "timedOut",
            "interrupted",
        }


@dataclass(frozen=True)
class ParsedReport:
    sha256: str
    tool_version: str
    started_at: datetime | None
    duration_ms: int | None
    tests: list[ParsedTest]
    global_errors: list[str]
    warnings: list[str] = field(default_factory=list)
    tool: str = "Playwright"  # shown in run names and drafts; JUnit XML, TestNG, Robot (QA5)


def clean(text: object, limit: int) -> str:
    """Strip ANSI colours, redact common secrets, and cap the length."""
    value = _ANSI.sub("", str(text or ""))
    for pattern, replacement in _SECRETS:
        value = pattern.sub(replacement, value)
    return value[:limit]


def _depth_ok(value: Any) -> bool:
    stack: list[tuple[Any, int]] = [(value, 1)]
    while stack:
        item, depth = stack.pop()
        if depth > MAX_DEPTH:
            return False
        if isinstance(item, dict):
            stack.extend((v, depth + 1) for v in item.values())
        elif isinstance(item, list):
            stack.extend((v, depth + 1) for v in item)
    return True


def _str(value: Any) -> str:
    return value if isinstance(value, str) else ""


def _int(value: Any) -> int | None:
    return int(value) if isinstance(value, int | float) and not isinstance(value, bool) else None


def _error(result: dict[str, Any]) -> ErrorInfo | None:
    errors = [e for e in result.get("errors") or [] if isinstance(e, dict)]
    first = errors[0] if errors else result.get("error")
    if not isinstance(first, dict):
        return None
    location = first.get("location") or result.get("errorLocation")
    where = ""
    if isinstance(location, dict) and _str(location.get("file")):
        line = _int(location.get("line"))
        where = f"{location['file'].replace(chr(92), '/').rsplit('/', 1)[-1]}" + (
            f":{line}" if line else ""
        )
    message = clean(first.get("message") or first.get("value") or "", MAX_MESSAGE)
    if not message.strip():
        message = "Error without a message"
    return ErrorInfo(
        message=message,
        stack=clean(first.get("stack"), MAX_STACK),
        snippet=clean(first.get("snippet"), MAX_MESSAGE),
        location=where,
    )


def _attachments(result: dict[str, Any]) -> tuple[dict[str, str], ...]:
    """Name, content type and path only; inline bodies are dropped (D6)."""
    kept = []
    for a in result.get("attachments") or []:
        if isinstance(a, dict) and _str(a.get("path")):
            kept.append(
                {
                    "name": _str(a.get("name"))[:100],
                    "content_type": _str(a.get("contentType"))[:100],
                    "path": a["path"][:500],
                }
            )
    return tuple(kept[:20])


def _walk(suite: dict[str, Any], path: tuple[str, ...], out: list[ParsedTest]) -> None:
    title = _str(suite.get("title"))
    here = path + ((title,) if title else ())
    for spec in suite.get("specs") or []:
        if not isinstance(spec, dict):
            continue
        spec_path = (*here, _str(spec.get("title")) or "(untitled)")
        tags = tuple(t.lstrip("@")[:50] for t in spec.get("tags") or [] if isinstance(t, str))
        for test in spec.get("tests") or []:
            if not isinstance(test, dict):
                continue
            results = [r for r in test.get("results") or [] if isinstance(r, dict)]
            final = max(results, key=lambda r: _int(r.get("retry")) or 0) if results else {}
            out.append(
                ParsedTest(
                    external_id=_str(spec.get("id"))[:150] or "/".join(spec_path)[:150],
                    title_path=spec_path,
                    file=_str(spec.get("file")) or (path[0] if path else ""),
                    line=_int(spec.get("line")),
                    project=_str(test.get("projectName"))[:100],
                    tags=tags,
                    outcome=_str(test.get("status")) or "skipped",
                    expected_status=_str(test.get("expectedStatus")) or "passed",
                    final_status=_str(final.get("status")) or "skipped",
                    retries=_int(final.get("retry")) or 0,
                    duration_ms=_int(final.get("duration")) or 0,
                    error=_error(final),
                    attachments=_attachments(final),
                )
            )
            if len(out) > MAX_TESTS:
                raise ReportError(f"The report has more than {MAX_TESTS:,} tests.")
    for child in suite.get("suites") or []:
        if isinstance(child, dict):
            _walk(child, here, out)


def parse(data: bytes) -> ParsedReport:
    if len(data) > MAX_BYTES:
        raise ReportError("Reports can be at most 20 MB.")
    try:
        raw = json.loads(data.decode("utf-8-sig"))
    except UnicodeDecodeError:
        raise ReportError("The report isn't UTF-8 text.") from None
    except RecursionError:
        raise ReportError("The report is nested too deeply.") from None
    except json.JSONDecodeError as exc:
        raise ReportError(f"The report isn't valid JSON (line {exc.lineno}).") from None
    if not isinstance(raw, dict) or not _depth_ok(raw):
        raise ReportError("The report is nested too deeply or isn't a JSON object.")
    config = raw.get("config")
    suites = raw.get("suites")
    version = _str(config.get("version")) if isinstance(config, dict) else ""
    if not isinstance(suites, list) or not version:
        raise ReportError(
            "This doesn't look like a Playwright JSON report. "
            "Create one with: npx playwright test --reporter=json > results.json"
        )
    tests: list[ParsedTest] = []
    for suite in suites:
        if isinstance(suite, dict):
            _walk(suite, (), tests)
    stats: dict[str, Any] = raw["stats"] if isinstance(raw.get("stats"), dict) else {}
    started = None
    if _str(stats.get("startTime")):
        try:
            started = datetime.fromisoformat(stats["startTime"].replace("Z", "+00:00"))
        except ValueError:
            started = None
    duration = stats.get("duration")
    global_errors = [
        clean(e.get("message"), MAX_MESSAGE)
        for e in raw.get("errors") or []
        if isinstance(e, dict) and e.get("message")
    ]
    warnings = []
    major = version.split(".")[:2]
    numeric = len(major) == 2 and major[0].isdigit() and major[1].isdigit()
    if numeric and (int(major[0]), int(major[1])) < (1, 40):
        warnings.append(f"Playwright {version} is older than 1.40; some fields may be missing.")
    expected_unexpected = (stats.get("expected"), stats.get("unexpected"))
    if all(isinstance(n, int) for n in expected_unexpected):
        counted = sum(1 for t in tests if t.outcome in {"expected", "unexpected"})
        if counted != sum(expected_unexpected):  # type: ignore[arg-type]
            warnings.append("The report's totals don't match its tests; the tests were used.")
    return ParsedReport(
        sha256=hashlib.sha256(data).hexdigest(),
        tool_version=version[:40],
        started_at=started,
        duration_ms=int(duration) if isinstance(duration, int | float) else None,
        tests=tests,
        global_errors=global_errors,
        warnings=warnings,
    )
