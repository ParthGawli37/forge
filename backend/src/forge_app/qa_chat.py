"""The QA chat agent: the system prompt for the tester's own model, and the tool calls it makes.

Tool calls are a fenced ``forge`` JSON block at the end of a reply, so every provider (and a
small local model) can use them: no provider-specific function calling is needed.
"""

from __future__ import annotations

import json
import re
from typing import Any

from pydantic import BaseModel, Field, ValidationError, field_validator

AGENT_TOOLS = ("open_website", "open_app", "look", "run_steps", "run_suite", "close")
LOCAL_TOOLS = ("make_excel",)
SUITE_TOOLS = ("maven", "gradle", "pytest", "robot")
# Tools that run code or install something on the tester's computer: the tester confirms.
CONFIRM = ("run_suite",)

_BLOCK = re.compile(r"```forge[ \t]*\n(\{.*?\})\s*```", re.S)
_PACKAGE = re.compile(r"^[A-Za-z][\w]*(\.[A-Za-z][\w]*)+(/[\w.$]+)?$")

STEP_GRAMMAR = """\
open https://example.com
click "Sign in"            (buttons, links, tabs, labels, text; css=..., testid=... also work)
type "user@example.com" into "Email"
type "${env:APP_PASSWORD}" into "Password"   (secrets come from the tester's environment)
select "India" from "Country"
check "Remember me" / uncheck "Remember me"
press "Enter" in "Search" / press back / press home (Android)
scroll to "Footer" / swipe up|down|left|right
expect text "Welcome" / expect no text "Error" / expect "Logout" to be visible
expect url contains "/dashboard" / expect title "Shop"
wait 2 / take screenshot "after login"
launch app com.example.app (Android)"""


def system_prompt(agent: dict[str, Any]) -> str:
    inv = agent.get("inventory") or {}
    if agent.get("connected"):
        browsers = ", ".join(f"{b['id']} ({b['label']})" for b in inv.get("browsers", [])) or "none"
        devices = (
            ", ".join(
                f"{d['id']} ({d['label']}{'' if d.get('ready', True) else ', not ready'})"
                for d in inv.get("devices", [])
            )
            or "none"
        )
        session = inv.get("session")
        where = (
            f"{session.get('target')} at {session.get('location')}" if session else "nothing open"
        )
        state = (
            f"The FORGE agent on the tester's computer is CONNECTED.\n"
            f"Browsers: {browsers}\nAndroid devices and emulators: {devices}\n"
            f"Currently open: {where}"
        )
    else:
        state = (
            "The FORGE agent is NOT connected, so browser, app and suite tools cannot run. "
            "If the tester asks for one, tell them to click 'Connect your PC' at the top of the "
            "chat and run the command it shows."
        )
    return f"""You are FORGE, a hands-on QA and software testing agent. You chat with the tester,
read the documents they attach, design test cases and scenarios, and drive real browsers and
Android apps on their computer through the FORGE agent. You know manual testing, Selenium
(Java, Python), Playwright, Appium, TestNG, JUnit, pytest and Robot Framework.

{state}

To act, end your reply with exactly ONE tool call block, nothing after it:
```forge
{{"tool": "open_website", "url": "https://example.com"}}
```
Tools:
- open_website {{"url", "target"?}}: open a site in a fresh browser window. target is a browser
  id from the list above; leave it out and FORGE asks the tester which one to use.
- open_app {{"target"?, "app"?, "apk"?}}: start an Android session on a device or emulator
  (target = its id). app = package or package/activity; apk = full path of an .apk on the
  tester's computer to install first. Leave target out and FORGE asks the tester.
- look {{}}: read the current page or screen (text and the elements you can act on).
- run_steps {{"steps": [...]}}: run plain-language steps in the open browser or app, one per line:
{STEP_GRAMMAR}
- run_suite {{"runner": "maven"|"gradle"|"pytest"|"robot", "dir", "args"?}}: run an existing
  automation project on the tester's computer (Selenium Java = maven or gradle; Selenium Python
  and Playwright Python = pytest). The tester confirms before it runs.
- close {{}}: close the open browser or app session.
- make_excel {{"filename", "sheets": [{{"name", "columns": [...], "rows": [[...], ...]}}]}}:
  give the tester an Excel workbook (test cases, test plans, bug reports, traceability, run
  results). Excel is the only document format you produce.

Rules: one tool per reply. After a tool runs you receive a message starting with
"[tool result]"; read it before deciding the next step, and look before acting on an unknown
page. Use exact element names from look. Never invent results, element names or pass/fail
outcomes. When you only need to talk, answer without a tool block. Keep replies short."""


class _OpenWebsite(BaseModel):
    url: str = Field(min_length=4, max_length=2000)
    target: str | None = Field(default=None, max_length=200)

    @field_validator("url")
    @classmethod
    def _http(cls, v: str) -> str:
        v = v.strip()
        if not re.match(r"^https?://", v, re.I):
            v = "https://" + v
        return v


class _OpenApp(BaseModel):
    target: str | None = Field(default=None, max_length=200)
    app: str | None = Field(default=None, max_length=300)
    apk: str | None = Field(default=None, max_length=1000)

    @field_validator("app")
    @classmethod
    def _pkg(cls, v: str | None) -> str | None:
        if v and not _PACKAGE.match(v.strip()):
            raise ValueError("app must be a package name such as com.example.app")
        return v.strip() if v else None

    @field_validator("apk")
    @classmethod
    def _apk(cls, v: str | None) -> str | None:
        if v and not v.strip().lower().endswith(".apk"):
            raise ValueError("apk must be the path of an .apk file")
        return v.strip() if v else None


class _Empty(BaseModel):
    pass


class _RunSteps(BaseModel):
    steps: list[str] = Field(min_length=1, max_length=60)

    @field_validator("steps")
    @classmethod
    def _short(cls, v: list[str]) -> list[str]:
        steps = [s.strip()[:500] for s in v if s.strip()]
        if not steps:
            raise ValueError("give at least one step")
        return steps


class _RunSuite(BaseModel):
    runner: str
    dir: str = Field(min_length=1, max_length=1000)
    args: list[str] = Field(default_factory=list, max_length=30)

    @field_validator("runner")
    @classmethod
    def _tool(cls, v: str) -> str:
        if v not in SUITE_TOOLS:
            raise ValueError(f"runner must be one of {', '.join(SUITE_TOOLS)}")
        return v


class Sheet(BaseModel):
    name: str = Field(default="Sheet1", max_length=60)
    columns: list[str] = Field(default_factory=list, max_length=100)
    rows: list[list[Any]] = Field(default_factory=list, max_length=5000)


class MakeExcel(BaseModel):
    filename: str = Field(default="forge.xlsx", max_length=120)
    sheets: list[Sheet] = Field(min_length=1, max_length=20)


_ARGS: dict[str, type[BaseModel]] = {
    "open_website": _OpenWebsite,
    "open_app": _OpenApp,
    "look": _Empty,
    "run_steps": _RunSteps,
    "run_suite": _RunSuite,
    "close": _Empty,
    "make_excel": MakeExcel,
}


class ParsedReply(BaseModel):
    text: str
    tool: str | None = None
    args: dict[str, Any] = Field(default_factory=dict)
    error: str | None = None


def parse_reply(raw: str) -> ParsedReply:
    """Split a model reply into its text and at most one validated tool call."""
    for match in reversed(list(_BLOCK.finditer(raw))):
        try:
            data = json.loads(match.group(1))
        except json.JSONDecodeError:
            continue
        if not isinstance(data, dict) or "tool" not in data:
            continue
        text = (raw[: match.start()] + raw[match.end() :]).strip()
        tool = str(data.pop("tool"))
        spec = _ARGS.get(tool)
        if spec is None:
            return ParsedReply(text=text, error=f"unknown tool {tool!r}")
        try:
            args = spec.model_validate(data).model_dump(exclude_none=True)
        except ValidationError as exc:
            first = exc.errors()[0]
            return ParsedReply(text=text, error=f"{tool}: {first.get('msg', 'invalid arguments')}")
        return ParsedReply(text=text, tool=tool, args=args)
    return ParsedReply(text=raw.strip())


def choices_for(tool: str, args: dict[str, Any], inventory: dict[str, Any]) -> list[dict[str, str]]:
    """The targets the tester picks from when the model left the choice open (or named one
    that isn't there). Empty when no choice is needed."""
    if tool == "open_website":
        options = inventory.get("browsers", [])
    elif tool == "open_app":
        options = [d for d in inventory.get("devices", []) if d.get("ready", True)]
    else:
        return []
    ids = {o["id"] for o in options}
    if args.get("target") in ids:
        return []
    if len(options) == 1:
        args["target"] = options[0]["id"]
        return []
    return [{"id": o["id"], "label": o["label"]} for o in options]
