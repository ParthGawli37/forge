"""Turn a table into test cases: guess which column is which, then build and validate cases.

Two common sheet layouts both work:
- one row per case, with numbered steps and expected results in multi-line cells;
- one row per step, where rows with an empty title continue the case above.
"""

import re
from collections.abc import Mapping
from dataclasses import dataclass, field

from testforge.models import Priority, TestCaseStatus
from testforge.transfer.tables import Table, TransferError

FIELDS = ("title", "preconditions", "steps", "expected", "priority", "status", "suite")
MAX_STEPS = 100
MAX_TITLE = 300
MAX_STEP_TEXT = 2000
MAX_TEXT = 10_000
MAX_SUITE = 200

_SYNONYMS: dict[str, tuple[str, ...]] = {
    "title": (
        "title",
        "test case",
        "test case title",
        "test case name",
        "test title",
        "test name",
        "name",
        "summary",
        "scenario",
        "test scenario",
    ),
    "preconditions": ("preconditions", "precondition", "pre conditions", "prerequisites", "setup"),
    "steps": (
        "steps",
        "test steps",
        "step",
        "action",
        "actions",
        "step description",
        "procedure",
        "test steps description",
    ),
    "expected": (
        "expected",
        "expected result",
        "expected results",
        "expected outcome",
        "expected behaviour",
        "expected behavior",
    ),
    "priority": ("priority", "importance"),
    "status": ("status", "state"),
    "suite": ("suite", "test suite", "module", "feature", "area", "component"),
}

_PRIORITY = {
    "critical": Priority.CRITICAL,
    "blocker": Priority.CRITICAL,
    "urgent": Priority.CRITICAL,
    "p0": Priority.CRITICAL,
    "highest": Priority.CRITICAL,
    "high": Priority.HIGH,
    "major": Priority.HIGH,
    "p1": Priority.HIGH,
    "medium": Priority.MEDIUM,
    "normal": Priority.MEDIUM,
    "moderate": Priority.MEDIUM,
    "p2": Priority.MEDIUM,
    "low": Priority.LOW,
    "minor": Priority.LOW,
    "trivial": Priority.LOW,
    "lowest": Priority.LOW,
    "p3": Priority.LOW,
    "p4": Priority.LOW,
}
_STATUS = {
    "draft": TestCaseStatus.DRAFT,
    "new": TestCaseStatus.DRAFT,
    "in progress": TestCaseStatus.DRAFT,
    "in review": TestCaseStatus.DRAFT,
    "ready": TestCaseStatus.READY,
    "approved": TestCaseStatus.READY,
    "active": TestCaseStatus.READY,
    "ready for execution": TestCaseStatus.READY,
    "deprecated": TestCaseStatus.DEPRECATED,
    "obsolete": TestCaseStatus.DEPRECATED,
    "retired": TestCaseStatus.DEPRECATED,
    "archived": TestCaseStatus.DEPRECATED,
}
_NUMBERED = re.compile(r"^\s*(?:step\s*)?\d{1,3}\s*[.):\-]\s*", re.IGNORECASE)
_BULLET = re.compile(r"^\s*[-*•]\s+")


def _norm(header: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9]+", " ", header.lower()).split())


def suggest_mapping(headers: list[str]) -> dict[str, int | None]:
    """Field -> column index (or None). Exact synonyms first, then "contains" matches; a
    column is used for at most one field."""
    normalised = [_norm(h) for h in headers]
    mapping: dict[str, int | None] = dict.fromkeys(FIELDS)
    used: set[int] = set()
    for exact in (True, False):
        for name in FIELDS:
            if mapping[name] is not None:
                continue
            for i, header in enumerate(normalised):
                if i in used or not header:
                    continue
                synonyms = _SYNONYMS[name]
                hit = header in synonyms if exact else any(s in header for s in synonyms)
                if hit:
                    mapping[name] = i
                    used.add(i)
                    break
    return mapping


def split_lines(text: str) -> list[str]:
    """Split a multi-line cell into items, dropping "1." / "Step 2:" / bullet prefixes."""
    items = []
    for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        cleaned = _BULLET.sub("", _NUMBERED.sub("", line)).strip()
        if cleaned:
            items.append(cleaned)
    return items


_NUMBER = re.compile(r"^\s*(?:step\s*)?(\d{1,3})\s*[.):\-]\s*(.*)$", re.IGNORECASE)


def _numbered_items(text: str) -> dict[int, str] | None:
    """{step number: text} when every non-empty line is numbered, else None."""
    items: dict[int, str] = {}
    for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        if not line.strip():
            continue
        match = _NUMBER.match(line)
        if match is None:
            return None
        number, body = int(match.group(1)), match.group(2).strip()
        items[number] = f"{items[number]}\n{body}" if number in items else body
    return items or None


def pair_steps(steps_text: str, expected_text: str) -> list[dict[str, str]]:
    actions = split_lines(steps_text)
    if not actions:
        return []
    numbered = _numbered_items(expected_text)
    if numbered and max(numbered) <= len(actions):
        # "2. Receipt shown" belongs to step 2, even when step 1 has no expected result.
        expected = [numbered.get(n, "") for n in range(1, len(actions) + 1)]
        return [
            {"action": a[:MAX_STEP_TEXT], "expected": e[:MAX_STEP_TEXT]}
            for a, e in zip(actions, expected, strict=True)
        ]
    expected = split_lines(expected_text)
    if len(expected) == 1 and len(actions) > 1:
        expected = [""] * (len(actions) - 1) + expected  # one overall result: the last step
    if len(expected) > len(actions):
        keep = len(actions) - 1
        expected = [*expected[:keep], "\n".join(expected[keep:])]
    expected += [""] * (len(actions) - len(expected))
    return [
        {"action": a[:MAX_STEP_TEXT], "expected": e[:MAX_STEP_TEXT]}
        for a, e in zip(actions, expected, strict=True)
    ]


@dataclass(frozen=True)
class RowIssue:
    row: int  # spreadsheet row number (header is row 1)
    message: str
    blocking: bool = False


@dataclass
class ImportedCase:
    row: int
    title: str
    preconditions: str = ""
    steps: list[dict[str, str]] = field(default_factory=list)
    priority: Priority = Priority.MEDIUM
    status: TestCaseStatus = TestCaseStatus.DRAFT
    suite: str = ""


@dataclass(frozen=True)
class ImportResult:
    cases: list[ImportedCase]
    issues: list[RowIssue]
    suites: list[str]

    @property
    def blocking(self) -> list[RowIssue]:
        return [i for i in self.issues if i.blocking]


def validate_mapping(table: Table, mapping: Mapping[str, int | None]) -> dict[str, int | None]:
    clean: dict[str, int | None] = {}
    for name in FIELDS:
        index = mapping.get(name)
        if index is not None and not 0 <= index < len(table.headers):
            raise TransferError(f"The column chosen for {name} doesn't exist.")
        clean[name] = index
    unknown = set(mapping) - set(FIELDS)
    if unknown:
        raise TransferError(f"Unknown field(s): {', '.join(sorted(unknown))}.")
    if clean["title"] is None:
        raise TransferError("Choose the column that holds the test case title.")
    taken = [i for i in clean.values() if i is not None]
    if len(taken) != len(set(taken)):
        raise TransferError("Each column can be used for one field only.")
    return clean


def build_cases(table: Table, mapping: Mapping[str, int | None]) -> ImportResult:
    cols = validate_mapping(table, mapping)

    def get(row: list[str], name: str) -> str:
        index = cols[name]
        if index is None or index >= len(row):
            return ""
        return row[index].strip()

    cases: list[ImportedCase] = []
    issues: list[RowIssue] = []
    for offset, row in enumerate(table.rows):
        number = offset + 2
        title = get(row, "title")
        steps = pair_steps(get(row, "steps"), get(row, "expected"))
        if not title:
            if not any(row):
                continue
            if steps and cases:
                cases[-1].steps.extend(steps)  # one row per step: continue the case above
            elif steps:
                issues.append(RowIssue(number, "Steps without a test case above them.", True))
            else:
                issues.append(RowIssue(number, "No title, so this row is skipped."))
            continue
        case = ImportedCase(row=number, title=title, steps=steps)
        if len(title) > MAX_TITLE:
            case.title = title[:MAX_TITLE]
            issues.append(RowIssue(number, f"Title cut to {MAX_TITLE} characters."))
        case.preconditions = get(row, "preconditions")[:MAX_TEXT]
        case.suite = get(row, "suite")[:MAX_SUITE]
        raw_priority = get(row, "priority")
        if raw_priority:
            priority = _PRIORITY.get(_norm(raw_priority).replace(" ", ""))
            if priority is None:
                issues.append(RowIssue(number, f"Unknown priority {raw_priority!r}; using medium."))
            else:
                case.priority = priority
        raw_status = get(row, "status")
        if raw_status:
            status = _STATUS.get(_norm(raw_status))
            if status is None:
                issues.append(
                    RowIssue(number, f"Status {raw_status!r} isn't known; saved as draft.")
                )
            else:
                case.status = status
        cases.append(case)
    for case in cases:
        if len(case.steps) > MAX_STEPS:
            issues.append(RowIssue(case.row, f"More than {MAX_STEPS} steps.", True))
    if not cases:
        issues.append(RowIssue(1, "No test cases found under the header row.", True))
    # Suite names match case-insensitively; the first spelling in the file wins.
    canonical: dict[str, str] = {}
    for case in cases:
        if case.suite:
            case.suite = canonical.setdefault(case.suite.lower(), case.suite)
    suites = sorted(canonical.values(), key=str.lower)
    return ImportResult(cases, sorted(issues, key=lambda i: i.row), suites)
