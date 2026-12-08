"""The plain-language scenario format.

One step per line, written the way a tester would describe it::

    scenario: Owner sees this month's bill
    open http://localhost:8000
    type "owner@example.test" into "Email"
    type "${env:DEMO_PASSWORD}" into "Password"
    click "Sign in"
    expect text "Welcome"

Parsing is deterministic: each line must match one known pattern. A line that matches none
gets an error with its line number and, when one is close, the pattern it probably meant.
Blank lines and lines starting with ``#`` are ignored.
"""

from __future__ import annotations

import difflib
import json
import re
from pathlib import Path

from forge_agent.steps import (
    Action,
    Scenario,
    ScenarioError,
    Step,
    scenario_from_dict,
    validate_step,
)

_Q = r"\"((?:[^\"\\]|\\.)*)\""  # a double-quoted string with \" escapes

# (pattern, action, group index of target, group index of value). Order matters: the more
# specific pattern goes first.
_PATTERNS: list[tuple[re.Pattern[str], Action, int | None, int | None]] = [
    (re.compile(rf"^(?:launch|start|open)\s+(?:the\s+)?app\s+{_Q}$", re.I), Action.LAUNCH, None, 1),
    (re.compile(r"^(?:launch|start|open)\s+(?:the\s+)?app\s+(\S+)$", re.I), Action.LAUNCH, None, 1),
    (re.compile(r"^(?:open|go to|visit|navigate to)\s+(\S+)$", re.I), Action.OPEN, None, 1),
    (re.compile(r"^swipe\s+(up|down|left|right)$", re.I), Action.SWIPE, None, 1),
    (re.compile(rf"^scroll\s+(?:down\s+)?to\s+{_Q}$", re.I), Action.SCROLL_TO, 1, None),
    (re.compile(r"^(?:press|go)\s+(back|home)$", re.I), Action.PRESS, None, 1),
    (re.compile(rf"^(?:type|enter)\s+{_Q}\s+(?:into|in)\s+{_Q}$", re.I), Action.FILL, 2, 1),
    (re.compile(rf"^fill\s+{_Q}\s+with\s+{_Q}$", re.I), Action.FILL, 1, 2),
    (re.compile(rf"^(?:select|choose)\s+{_Q}\s+(?:in|from)\s+{_Q}$", re.I), Action.SELECT, 2, 1),
    (re.compile(rf"^uncheck\s+{_Q}$", re.I), Action.UNCHECK, 1, None),
    (re.compile(rf"^(?:check|tick)\s+{_Q}$", re.I), Action.CHECK, 1, None),
    (re.compile(rf"^(?:click|tap|press button)\s+(?:on\s+)?{_Q}$", re.I), Action.CLICK, 1, None),
    (re.compile(rf"^press\s+{_Q}\s+in\s+{_Q}$", re.I), Action.PRESS, 2, 1),
    (re.compile(rf"^press\s+{_Q}$", re.I), Action.PRESS, None, 1),
    (
        re.compile(
            rf"^(?:expect|verify|check that)\s+(?:the page )?(?:does not show|no text)\s+{_Q}$",
            re.I,
        ),
        Action.EXPECT_NO_TEXT,
        None,
        1,
    ),
    (
        re.compile(rf"^(?:expect|verify|check that)\s+(?:the page )?(?:shows|text)\s+{_Q}$", re.I),
        Action.EXPECT_TEXT,
        None,
        1,
    ),
    (
        re.compile(rf"^(?:expect|verify|check that)\s+{_Q}\s+(?:to be|is)\s+visible$", re.I),
        Action.EXPECT_VISIBLE,
        1,
        None,
    ),
    (
        re.compile(rf"^(?:expect|verify)\s+(?:the )?(?:url|address)\s+contains\s+{_Q}$", re.I),
        Action.EXPECT_URL,
        None,
        1,
    ),
    (
        re.compile(rf"^(?:expect|verify)\s+(?:the )?title\s+(?:contains\s+)?{_Q}$", re.I),
        Action.EXPECT_TITLE,
        None,
        1,
    ),
    (
        re.compile(r"^wait\s+(\d+(?:\.\d+)?)\s*(?:s|sec|secs|second|seconds)?$", re.I),
        Action.WAIT,
        None,
        1,
    ),
    (re.compile(rf"^(?:take a )?screenshot(?:\s+{_Q})?$", re.I), Action.SCREENSHOT, None, 1),
]

# Shown when a line matches nothing; difflib picks the closest one.
EXAMPLES = [
    "open https://example.com",
    'type "text" into "Field"',
    'fill "Field" with "text"',
    'select "Option" in "Dropdown"',
    'check "Checkbox"',
    'uncheck "Checkbox"',
    'click "Button or link"',
    'press "Enter"',
    'expect text "Something on the page"',
    'expect no text "Error"',
    'expect "Element" to be visible',
    'expect url contains "/dashboard"',
    'expect title "Home"',
    "wait 2 seconds",
    'screenshot "after login"',
    'launch app "com.example.app"',
    "swipe up",
    'scroll to "Settings"',
    "press back",
]


_ESCAPES = {"n": "\n", "t": "\t", "r": "\r"}


def _unescape(text: str | None) -> str | None:
    """``\\n``, ``\\t`` and ``\\r`` are line breaks and tabs; any other escaped character
    stands for itself (``\\"`` and ``\\\\``)."""
    if text is None:
        return None
    return re.sub(r"\\(.)", lambda m: _ESCAPES.get(m.group(1), m.group(1)), text)


def parse_line(text: str, line: int | None = None) -> Step | None:
    """Parse one line. Returns ``None`` for blank lines and comments."""
    stripped = text.strip()
    if not stripped or stripped.startswith("#"):
        return None
    for pattern, action, t_group, v_group in _PATTERNS:
        m = pattern.match(stripped)
        if m:
            target = _unescape(m.group(t_group)) if t_group else None
            value = _unescape(m.group(v_group)) if v_group else None
            return validate_step(Step(action, target, value, line=line))
    hint = difflib.get_close_matches(stripped, EXAMPLES, n=1, cutoff=0.4)
    suggestion = f" Did you mean: {hint[0]}" if hint else ""
    raise ScenarioError(f"I don't understand {stripped!r}.{suggestion}", line)


def parse_scenario(text: str, default_name: str = "Untitled scenario") -> Scenario:
    name = default_name
    steps: list[Step] = []
    # Lines end only at \n (and \r\n). str.splitlines() would also split on characters such as
    # U+2028 that can legitimately sit inside a quoted value.
    for number, raw in enumerate(text.replace("\r\n", "\n").split("\n"), start=1):
        header = re.match(r"^\s*scenario\s*:\s*(.+?)\s*$", raw, re.I)
        if header:
            name = header.group(1)
            continue
        step = parse_line(raw, number)
        if step is not None:
            steps.append(step)
    if not steps:
        raise ScenarioError("the scenario has no steps")
    return Scenario(name, steps)


def load_scenario(path: Path) -> Scenario:
    """Load ``.json`` scenarios as JSON and anything else as plain language."""
    text = path.read_text(encoding="utf-8")
    if path.suffix.lower() == ".json":
        try:
            data = json.loads(text)
        except json.JSONDecodeError as exc:
            raise ScenarioError(f"not valid JSON: {exc.msg}", exc.lineno) from None
        return scenario_from_dict(data)
    return parse_scenario(text, default_name=path.stem.replace("-", " ").replace("_", " "))


def to_plain_language(scenario: Scenario) -> str:
    """Write a scenario back out in the plain-language format (round-trips with the parser)."""

    def q(text: str | None) -> str:
        out = (text or "").replace("\\", "\\\\").replace('"', '\\"')
        out = out.replace("\n", "\\n").replace("\r", "\\r").replace("\t", "\\t")
        return '"' + out + '"'

    # The name is one line: a line break in it would turn the rest into steps when read back.
    lines = ["scenario: " + " ".join(scenario.name.split())]
    for s in scenario.steps:
        match s.action:
            case Action.OPEN:
                lines.append(f"open {s.value}")
            case Action.CLICK:
                lines.append(f"click {q(s.target)}")
            case Action.FILL:
                lines.append(f"type {q(s.value)} into {q(s.target)}")
            case Action.SELECT:
                lines.append(f"select {q(s.value)} in {q(s.target)}")
            case Action.CHECK:
                lines.append(f"check {q(s.target)}")
            case Action.UNCHECK:
                lines.append(f"uncheck {q(s.target)}")
            case Action.PRESS:
                lines.append(f"press {q(s.value)}" + (f" in {q(s.target)}" if s.target else ""))
            case Action.EXPECT_TEXT:
                lines.append(f"expect text {q(s.value)}")
            case Action.EXPECT_NO_TEXT:
                lines.append(f"expect no text {q(s.value)}")
            case Action.EXPECT_VISIBLE:
                lines.append(f"expect {q(s.target)} to be visible")
            case Action.EXPECT_URL:
                lines.append(f"expect url contains {q(s.value)}")
            case Action.EXPECT_TITLE:
                lines.append(f"expect title {q(s.value)}")
            case Action.WAIT:
                lines.append(f"wait {s.value} seconds")
            case Action.SCREENSHOT:
                lines.append("screenshot" + (f" {q(s.value)}" if s.value else ""))
            case Action.LAUNCH:
                lines.append(f"launch app {q(s.value)}")
            case Action.SWIPE:
                lines.append(f"swipe {s.value}")
            case Action.SCROLL_TO:
                lines.append(f"scroll to {q(s.target)}")
    return "\n".join(lines) + "\n"
