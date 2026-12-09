"""Parse test results from Java and Python tools into the rows the Playwright import uses (QA5).

Three formats, recognised by their root element:

- JUnit XML (``<testsuites>`` or ``<testsuite>``): Maven Surefire and Failsafe, Gradle, pytest
  ``--junitxml``, TestNG's ``junitreports``, Jest and most CI tools. Surefire's
  ``flakyFailure`` (failed, then passed on a rerun) marks a test flaky.
- TestNG's own ``testng-results.xml``. Configuration methods (``@BeforeMethod`` and friends)
  are left out unless they failed, because a failed setup is why tests after it are skipped.
- Robot Framework ``output.xml`` (Robot 4 to 7). The failing keyword is named in the draft.

One file, or a ZIP of them (Surefire writes one file per class). XML is parsed with
defusedxml and DTDs are refused, so entities can't expand or reach files. Text is cleaned
with the Playwright importer's secret redaction; the raw files are never stored (D2).
"""

import hashlib
import io
import lzma
import math
import posixpath
import re
import zipfile
import zlib
from datetime import UTC, datetime
from xml.etree.ElementTree import Element, ParseError

from defusedxml import DefusedXmlException
from defusedxml.ElementTree import fromstring

from testforge.playwright.report import (
    MAX_BYTES,
    MAX_MESSAGE,
    MAX_STACK,
    MAX_TESTS,
    ErrorInfo,
    ParsedReport,
    ParsedTest,
    ReportError,
    clean,
)

# corrupt, encrypted or unsupported ZIP members
_UNREADABLE = (zipfile.BadZipFile, RuntimeError, NotImplementedError, OSError, EOFError,
               zlib.error, lzma.LZMAError)  # fmt: skip
MAX_DURATION_MS = 2**31 - 1
MAX_ENTRIES = 2_000
MAX_UNPACKED = 100 * 1024 * 1024
MAX_FILE = 20 * 1024 * 1024
IMPORTANT_TAGS = frozenset({"critical", "smoke"})
HELP = (
    "Upload a JUnit XML file (Maven target/surefire-reports, Gradle build/test-results, "
    "pytest --junitxml), TestNG testng-results.xml, Robot Framework output.xml, or a ZIP of them."
)


def _name(element: Element) -> str:
    """The tag without its namespace."""
    return element.tag.rsplit("}", 1)[-1] if isinstance(element.tag, str) else ""


def _children(element: Element, tag: str) -> list[Element]:
    return [c for c in element if _name(c) == tag]


def _child(element: Element, tag: str) -> Element | None:
    return next((c for c in element if _name(c) == tag), None)


def _seconds_ms(value: str | None) -> int:
    try:
        seconds = float((value or "").replace(",", ""))
    except ValueError:
        return 0
    if not math.isfinite(seconds) or seconds < 0:
        return 0
    if seconds * 1000 > MAX_DURATION_MS:  # the database column is a 32-bit integer; 1e308 too
        raise TooMany("A test's time is too large to be right; check the file.")
    return int(seconds * 1000)


def _int(value: str | None) -> int | None:
    return int(value) if value and value.isdigit() and len(value) < 10 else None


def _time(value: str | None) -> datetime | None:
    """An ISO time; one without a zone is taken as UTC, as JUnit and Robot write local times
    without one and a wrong hour is better than no date. Robot 3 writes ``20240101 10:00:00``."""
    text = (value or "").strip()
    if not text or text.upper() == "N/A":
        return None
    for candidate in (text.replace("Z", "+00:00"), text.replace(" ", "T", 1)):
        try:
            parsed = datetime.fromisoformat(candidate)
        except ValueError:
            continue
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)
    try:
        return datetime.strptime(text[:17], "%Y%m%d %H:%M:%S").replace(tzinfo=UTC)
    except ValueError:
        return None


def _error(message: str | None, text: str | None, where: str = "") -> ErrorInfo:
    detail = (text or "").strip()
    first = (message or "").strip() or next(
        (line.strip() for line in detail.splitlines() if line.strip()), ""
    )
    return ErrorInfo(
        message=clean(first, MAX_MESSAGE) or "Failed without a message",
        stack=clean(detail, MAX_STACK),
        location=clean(where, 300),
    )


def _test(
    *,
    external_id: str,
    title_path: tuple[str, ...],
    file: str,
    line: int | None,
    status: str,
    duration_ms: int,
    error: ErrorInfo | None = None,
    tags: tuple[str, ...] = (),
    retries: int = 0,
    flaky: bool = False,
) -> ParsedTest:
    """``status`` is passed, failed or skipped. A flaky test passed after failing."""
    outcome = (
        "flaky" if flaky else {"passed": "expected", "failed": "unexpected"}.get(status, "skipped")
    )
    return ParsedTest(
        external_id=clean(external_id, 150),
        title_path=tuple(clean(t, 300) for t in title_path if t) or ("(untitled)",),
        file=clean(file, 300),
        line=line,
        project="",
        tags=tuple(clean(t, 50) for t in tags[:20]),
        outcome=outcome,
        expected_status="passed",
        final_status=status,
        retries=retries,
        duration_ms=duration_ms,
        error=error,
        attachments=(),
    )


# ---------- JUnit XML ----------

_PY_FRAME = re.compile(r"^([\w./\\-]+\.py):(\d+): ", re.M)


def _frame(classname: str, name: str, trace: str) -> str:
    """``File.java:42`` from the stack frame of the test method, or the last ``file.py:18``
    pytest prints, so failures group by where they happened."""
    method = re.escape(name.split("(", 1)[0].split("[", 1)[0])
    java = re.search(rf"at {re.escape(classname)}\.{method}\(([^():]+:\d+)\)", trace)
    if java:
        return java.group(1)
    python = _PY_FRAME.findall(trace)
    return f"{python[-1][0]}:{python[-1][1]}" if python else ""


_FAIL_TAGS = ("failure", "error")
_FLAKY_TAGS = ("flakyFailure", "flakyError")
_RERUN_TAGS = ("rerunFailure", "rerunError")


def _junit_case(case: Element, suite: str) -> ParsedTest:
    name = case.get("name") or "(untitled)"
    classname = case.get("classname") or suite
    file = case.get("file") or classname
    line = _int(case.get("line"))
    failure = next((c for c in case if _name(c) in _FAIL_TAGS), None)
    flaky = [c for c in case if _name(c) in _FLAKY_TAGS]
    reruns = [c for c in case if _name(c) in _RERUN_TAGS]
    where = f"{file}:{line}" if line else ""
    if failure is not None:
        status = "failed"
        where = where or _frame(classname, name, failure.text or "")
        error = _error(failure.get("message"), failure.text, where)
    elif _child(case, "skipped") is not None:
        status, error = "skipped", None
    else:
        status = "passed"
        error = _error(flaky[0].get("message"), flaky[0].text, where) if flaky else None
    return _test(
        external_id=f"{classname}::{name}",
        title_path=(file, *([classname] if classname != file else []), name),
        file=file,
        line=line,
        status=status,
        duration_ms=_seconds_ms(case.get("time")),
        error=error,
        retries=len(flaky) + len(reruns),
        flaky=status == "passed" and bool(flaky),
    )


def _junit(root: Element, out: list[ParsedTest]) -> datetime | None:
    started = None
    stack = [root]
    while stack:
        suite = stack.pop()
        started = started or _time(suite.get("timestamp"))
        nested = []
        for child in suite:
            tag = _name(child)
            if tag == "testcase":
                out.append(_junit_case(child, suite.get("name") or ""))
                _check_count(out)
            elif tag == "testsuite":
                nested.append(child)
        stack.extend(reversed(nested))  # document order
    return started


# ---------- TestNG ----------


def _testng_ms(value: str | None) -> int:
    """TestNG writes milliseconds; checked against the column like every other time."""
    text = (value or "").strip()
    return _seconds_ms(str(int(text) / 1000)) if text.isdigit() and len(text) < 300 else 0


def _testng(root: Element, out: list[ParsedTest]) -> datetime | None:
    started = None
    for suite in root.iter():
        if _name(suite) != "suite":
            continue
        started = started or _time(suite.get("started-at"))
        for test in _children(suite, "test"):
            for cls in _children(test, "class"):
                class_name = cls.get("name") or ""
                for method in _children(cls, "test-method"):
                    status = {"PASS": "passed", "FAIL": "failed"}.get(
                        method.get("status", ""), "skipped"
                    )
                    config = method.get("is-config") == "true"
                    if config and status != "failed":
                        continue
                    name = method.get("name") or "(untitled)"
                    error = None
                    if status == "failed":
                        exception = _child(method, "exception")
                        message = _child(exception, "message") if exception is not None else None
                        trace = (
                            _child(exception, "full-stacktrace") if exception is not None else None
                        )
                        first = (message.text if message is not None else "") or (
                            exception.get("class") if exception is not None else ""
                        )
                        trace_text = trace.text if trace is not None else ""
                        where = _frame(class_name, name, trace_text or "")
                        error = _error(first, trace_text, where)
                    title = f"[setup] {name}" if config else name
                    out.append(
                        _test(
                            external_id=f"{class_name}::{title}",
                            title_path=(test.get("name") or "", class_name, title),
                            file=class_name,
                            line=None,
                            status=status,
                            duration_ms=_testng_ms(method.get("duration-ms")),
                            error=error,
                        )
                    )
                    _check_count(out)
    return started


# ---------- Robot Framework ----------

_ROBOT_STATUS = {"PASS": "passed", "FAIL": "failed"}


def _robot_duration(status: Element) -> int:
    if status.get("elapsed") is not None:  # Robot 7
        return _seconds_ms(status.get("elapsed"))
    start, end = _time(status.get("starttime")), _time(status.get("endtime"))
    if start and end and end >= start:
        return _seconds_ms(str((end - start).total_seconds()))
    return 0


def _failing_keyword(test: Element) -> str:
    """The innermost keyword that failed, as "Name    arg    arg"."""
    found = ""
    stack = [test]
    while stack:
        node = stack.pop()
        for child in node:
            if _name(child) not in {"kw", "for", "iter", "if", "branch", "try", "while", "group"}:
                continue
            status = _child(child, "status")
            if status is not None and status.get("status") == "FAIL":
                if _name(child) == "kw":
                    holder = _child(child, "arguments")  # Robot 4 to 6; Robot 7 has no holder
                    args = _children(child if holder is None else holder, "arg")
                    words = [child.get("name") or "", *(a.text or "" for a in args[:4])]
                    found = "    ".join(words).strip()
                stack = [child]
                break
    return found


def _robot(root: Element, out: list[ParsedTest]) -> datetime | None:
    started = None
    stack: list[tuple[Element, tuple[str, ...], str]] = [
        (s, (), "") for s in reversed(_children(root, "suite"))
    ]
    while stack:
        suite, path, source = stack.pop()
        here = (*path, suite.get("name") or "")
        source = suite.get("source") or source
        file = source.replace("\\", "/").rsplit("/", 1)[-1] if source else here[-1]
        status_el = _child(suite, "status")
        if status_el is not None and started is None:
            started = _time(status_el.get("start") or status_el.get("starttime"))
        for test in _children(suite, "test"):
            status = _child(test, "status")
            raw = status.get("status", "") if status is not None else ""
            result = _ROBOT_STATUS.get(raw, "skipped")
            tags = [t.text or "" for t in test.iter() if _name(t) == "tag"]
            line = _int(test.get("line"))
            error = None
            if result == "failed":
                keyword = _failing_keyword(test)
                error = ErrorInfo(
                    message=clean((status.text if status is not None else "") or "", MAX_MESSAGE)
                    or "Failed without a message",
                    snippet=clean(f"Failing keyword: {keyword}" if keyword else "", MAX_MESSAGE),
                    location=clean(f"{file}:{line}" if line else file, 300),
                )
            name = test.get("name") or "(untitled)"
            out.append(
                _test(
                    external_id=".".join((*here, name)),  # Robot's long name
                    title_path=(file, *here[1:], name),
                    file=file,
                    line=line,
                    status=result,
                    duration_ms=_robot_duration(status) if status is not None else 0,
                    error=error,
                    tags=tuple(t.lower() for t in tags),
                )
            )
            _check_count(out)
        stack.extend((s, here, source) for s in reversed(_children(suite, "suite")))
    return started


def _robot_version(root: Element) -> str:
    generator = root.get("generator") or ""  # "Robot 7.0.1 (Python 3.12.1 on linux)"
    parts = generator.split()
    return parts[1][:40] if len(parts) > 1 and parts[0] == "Robot" else ""


# ---------- files and ZIPs ----------


class TooMany(ReportError):
    """A limit for the whole upload: never downgraded to a skipped file in a ZIP."""


def _check_count(out: list[ParsedTest], already: int = 0) -> None:
    if already + len(out) > MAX_TESTS:
        raise TooMany(f"The results have more than {MAX_TESTS:,} tests.")


def _parse_xml(data: bytes, name: str) -> Element:
    try:
        return fromstring(data, forbid_dtd=True)
    except DefusedXmlException:
        raise ReportError(f"{name} declares a DTD or entities, which aren't accepted.") from None
    except ParseError as exc:
        raise ReportError(f"{name} isn't valid XML ({exc}).") from None


def _one(data: bytes, name: str, out: list[ParsedTest]) -> tuple[str, str, datetime | None]:
    """Parse one file into ``out``; return its tool, version and start time."""
    root = _parse_xml(data, name)
    tag = _name(root)
    if tag in ("testsuites", "testsuite"):
        return "JUnit XML", "", _junit(root, out)
    if tag == "testng-results":
        return "TestNG", "", _testng(root, out)
    if tag == "robot":
        return "Robot Framework", _robot_version(root), _robot(root, out)
    raise ReportError(f"{name} isn't a result file FORGE knows. {HELP}")


def _zip_members(data: bytes) -> list[tuple[str, bytes]]:
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise ReportError("This ZIP file can't be read.") from None
    with archive:
        infos = [i for i in archive.infolist() if not i.is_dir()]
        if len(infos) > MAX_ENTRIES:
            raise ReportError(f"The ZIP has more than {MAX_ENTRIES:,} files.")
        xml = sorted(
            (i for i in infos if i.filename.lower().endswith(".xml")), key=lambda i: i.filename
        )
        if sum(i.file_size for i in xml) > MAX_UNPACKED:
            raise ReportError("The XML files in the ZIP unpack to more than 100 MB.")
        members = []
        for info in xml:
            try:
                with archive.open(info) as handle:
                    body = handle.read(MAX_FILE + 1)
            except _UNREADABLE:
                raise ReportError(f"{info.filename} can't be read from the ZIP.") from None
            if len(body) > MAX_FILE:
                raise ReportError(f"{info.filename} is larger than 20 MB.")
            members.append((posixpath.basename(info.filename) or info.filename, body))
    if not members:
        raise ReportError(f"The ZIP has no XML files. {HELP}")
    return members


def parse(data: bytes) -> ParsedReport:
    if len(data) > MAX_BYTES:
        raise ReportError("Uploads can be at most 20 MB.")
    is_zip = data[:4] == b"PK\x03\x04"
    members = _zip_members(data) if is_zip else [("The file", data)]
    tests: list[ParsedTest] = []
    tools: set[str] = set()
    version = ""
    started: datetime | None = None
    warnings: list[str] = []
    for name, body in members:
        found: list[ParsedTest] = []  # merged only once the whole file was read
        try:
            tool, file_version, file_started = _one(body, name, found)
        except TooMany:
            raise
        except ReportError as exc:
            if not is_zip:
                raise
            warnings.append(f"Skipped {name}: {exc}".split(". Upload")[0])
            continue
        _check_count(found, len(tests))
        tests.extend(found)
        tools.add(tool)
        version = version or file_version
        if file_started and (started is None or file_started < started):
            started = file_started
    if not tools:
        raise ReportError(f"No result files could be read. {HELP}")
    if not tests:
        warnings.append("The results hold no tests.")
    duration: int | None = sum(t.duration_ms for t in tests)
    if duration and duration > MAX_DURATION_MS:
        duration = None  # unknown rather than wrong; each test keeps its own time
        warnings.append("The total time is too large to store; each test keeps its own time.")
    return ParsedReport(
        sha256=hashlib.sha256(data).hexdigest(),
        tool_version=version,
        started_at=started,
        duration_ms=duration or None,
        tests=tests,
        global_errors=[],
        warnings=warnings[:20],
        tool=" + ".join(sorted(tools)),
    )
