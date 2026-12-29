"""Read a forge-agent run: one ``report.json``, or a ZIP of one or more run folders with their
screenshots. Nothing is extracted to disk; entries are read by name with size limits, and only
screenshots that a step names are kept. Text is cleaned with the Playwright importer's secret
redaction, on top of the agent's own masking.
"""

import hashlib
import io
import json
import lzma
import posixpath
import zipfile
import zlib
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from testforge.playwright.report import clean as _clean


def clean(text: object, limit: int) -> str:
    """The Playwright importer's cleaning, without NUL (PostgreSQL text cannot hold it)."""
    if not isinstance(text, str):
        return ""
    return _clean(text, limit).replace("\x00", "")


MAX_BYTES = 20 * 1024 * 1024
MAX_ENTRIES = 2_000
MAX_UNPACKED = 60 * 1024 * 1024
MAX_REPORT_BYTES = 5 * 1024 * 1024
MAX_SHOT_BYTES = 5 * 1024 * 1024
MAX_RUNS = 200
MAX_STEPS = 500
MAX_TEXT = 8 * 1024
MAX_EVIDENCE_ITEMS = 50
REPORT_NAME = "report.json"
STATUSES = frozenset({"passed", "failed", "skipped"})


class AgentReportError(ValueError):
    """The upload isn't a forge-agent report we can read; the message says why."""


@dataclass(frozen=True)
class AgentStep:
    index: int
    description: str
    action: str
    status: str
    duration_ms: int | None = None
    error: str = ""
    note: str = ""
    location: str = ""
    line: int | None = None
    screenshot: str = ""  # path inside the run folder, as the report names it


@dataclass(frozen=True)
class AgentRun:
    scenario: str
    driver: str
    started_at: datetime | None
    status: str
    duration_ms: int | None
    steps: tuple[AgentStep, ...]
    console_errors: tuple[str, ...] = ()
    failed_requests: tuple[str, ...] = ()
    page_errors: tuple[str, ...] = ()
    folder: str = ""
    # screenshot path (as named by a step) -> PNG bytes, only for shots present in the upload
    shots: dict[str, bytes] = field(default_factory=dict)

    @property
    def failed_step(self) -> AgentStep | None:
        return next((s for s in self.steps if s.status == "failed"), None)


@dataclass(frozen=True)
class AgentUpload:
    runs: tuple[AgentRun, ...]
    sha256: str
    warnings: list[str] = field(default_factory=list)


def _int(value: Any) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else None


def _time(value: Any) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    return parsed if parsed.tzinfo else None


def _texts(value: Any) -> tuple[str, ...]:
    if not isinstance(value, list):
        return ()
    return tuple(clean(v, MAX_TEXT) for v in value[:MAX_EVIDENCE_ITEMS] if isinstance(v, str))


def _shot_path(value: Any) -> str:
    """A screenshot path inside the run folder, or "" when it is missing or escapes the folder."""
    if not isinstance(value, str) or not value or "\\" in value or value.startswith("/"):
        return ""
    norm = posixpath.normpath(value)
    if norm.startswith("..") or not norm.lower().endswith(".png"):
        return ""
    return norm


def _step(raw: Any, position: int) -> AgentStep:
    if not isinstance(raw, dict):
        raise AgentReportError(f"Step {position} isn't an object.")
    status = raw.get("status")
    if not isinstance(status, str) or status not in STATUSES:
        raise AgentReportError(f"Step {position} has an unknown status.")
    description = clean(raw.get("description"), 2000).strip()
    if not description:
        raise AgentReportError(f"Step {position} has no description.")
    return AgentStep(
        index=_int(raw.get("index")) or position,
        description=description,
        action=clean(raw.get("action"), 40),
        status=status,
        duration_ms=_int(raw.get("duration_ms")),
        error=clean(raw.get("error"), MAX_TEXT),
        note=clean(raw.get("note"), 2000),
        location=clean(raw.get("location"), 2000),
        line=_int(raw.get("line")),
        screenshot=_shot_path(raw.get("screenshot")),
    )


def parse_run(data: bytes, *, folder: str = "") -> AgentRun:
    """One report.json, as forge-agent's runner writes it."""
    if len(data) > MAX_REPORT_BYTES:
        raise AgentReportError("A report.json can be at most 5 MB.")
    try:
        raw = json.loads(data)
    except (UnicodeDecodeError, json.JSONDecodeError, RecursionError):
        raise AgentReportError("This isn't valid JSON.") from None
    if not isinstance(raw, dict) or not isinstance(raw.get("steps"), list):
        raise AgentReportError("This isn't a forge-agent report: it has no steps.")
    scenario = clean(raw.get("scenario"), 300).strip()
    status = raw.get("status")
    if not scenario or not isinstance(status, str) or status not in STATUSES:
        raise AgentReportError("This isn't a forge-agent report: it has no scenario or status.")
    if len(raw["steps"]) > MAX_STEPS:
        raise AgentReportError(f"A run can have at most {MAX_STEPS} steps.")
    steps = tuple(_step(s, i) for i, s in enumerate(raw["steps"], 1))
    evidence = raw.get("evidence")
    if not isinstance(evidence, dict):
        evidence = {}
    return AgentRun(
        scenario=scenario,
        driver=clean(raw.get("driver"), 100),
        started_at=_time(raw.get("started_at")),
        status=raw["status"],
        duration_ms=_int(raw.get("duration_ms")),
        steps=steps,
        console_errors=_texts(evidence.get("console_errors")),
        failed_requests=_texts(evidence.get("failed_requests")),
        page_errors=_texts(evidence.get("page_errors")),
        folder=folder,
    )


# corrupt, encrypted or unsupported members
_UNREADABLE = (
    zipfile.BadZipFile,
    RuntimeError,
    NotImplementedError,
    OSError,
    EOFError,
    zlib.error,
    lzma.LZMAError,
)


def _read(archive: zipfile.ZipFile, info: zipfile.ZipInfo, limit: int) -> bytes:
    try:
        with archive.open(info) as handle:
            data = handle.read(limit + 1)
    except _UNREADABLE:
        # corrupt, encrypted or unsupported compression
        raise AgentReportError(f"{info.filename} can't be read from the ZIP.") from None
    if len(data) > limit:
        raise AgentReportError(f"{info.filename} is too large.")
    return data


def _from_zip(data: bytes, warnings: list[str]) -> list[AgentRun]:
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise AgentReportError("This ZIP file can't be read.") from None
    with archive:
        infos = [i for i in archive.infolist() if not i.is_dir()]
        if len(infos) > MAX_ENTRIES:
            raise AgentReportError(f"The ZIP has more than {MAX_ENTRIES:,} files.")
        if sum(i.file_size for i in infos) > MAX_UNPACKED:
            raise AgentReportError("The ZIP unpacks to more than 60 MB.")
        by_name = {i.filename: i for i in infos}
        reports = sorted(
            n for n in by_name if posixpath.basename(n) == REPORT_NAME and ".." not in n.split("/")
        )
        if not reports:
            raise AgentReportError("The ZIP has no report.json from forge-agent.")
        if len(reports) > MAX_RUNS:
            raise AgentReportError(f"A ZIP can hold at most {MAX_RUNS} runs.")
        runs = []
        cache: dict[str, bytes] = {}  # each entry is decompressed once, however often it's named
        for name in reports:
            folder = posixpath.dirname(name)
            run = parse_run(_read(archive, by_name[name], MAX_REPORT_BYTES), folder=folder)
            for step in run.steps:
                if not step.screenshot:
                    continue
                entry = by_name.get(posixpath.join(folder, step.screenshot))
                if entry is None:
                    warnings.append(f"{run.scenario}: screenshot {step.screenshot} is missing.")
                    continue
                if entry.filename not in cache:
                    cache[entry.filename] = _read(archive, entry, MAX_SHOT_BYTES)
                run.shots[step.screenshot] = cache[entry.filename]
            runs.append(run)
    return runs


def parse(data: bytes) -> AgentUpload:
    """A report.json, or a ZIP of run folders (each with report.json and shots/)."""
    if len(data) > MAX_BYTES:
        raise AgentReportError("The upload can be at most 20 MB.")
    if not data:
        raise AgentReportError("The file is empty.")
    warnings: list[str] = []
    if data.startswith(b"PK"):
        runs = _from_zip(data, warnings)
    else:
        runs = [parse_run(data)]
        if any(s.screenshot for r in runs for s in r.steps):
            warnings.append(
                "Screenshots aren't included: upload a ZIP of the run folder to keep them."
            )
    return AgentUpload(tuple(runs), hashlib.sha256(data).hexdigest(), warnings)
