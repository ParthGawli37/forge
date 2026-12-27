"""The jobs FORGE can give the paired forge-agent, and the arguments each one accepts."""

from __future__ import annotations

import re

from pydantic import BaseModel, Field, field_validator

SUITE_TOOLS = ("maven", "gradle", "pytest", "robot")

_PACKAGE = re.compile(r"^[A-Za-z][\w]*(\.[A-Za-z][\w]*)+(/[\w.$]+)?$")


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


ARGS: dict[str, type[BaseModel]] = {
    "open_website": _OpenWebsite,
    "open_app": _OpenApp,
    "look": _Empty,
    "run_steps": _RunSteps,
    "run_suite": _RunSuite,
    "close": _Empty,
}
