"""Drivers carry out steps on a real surface. The runner only knows this protocol, so a fake
driver tests the runner without a browser and an Android driver (QA4) slots in later."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

from forge_agent.steps import Step


class StepFailed(Exception):
    """The step ran but its check failed, or its target could not be found safely.
    ``sensitive``: the value may have reached a password field before the failure, so it must
    be treated as a secret in everything recorded afterwards."""

    def __init__(self, message: str, *, sensitive: bool = False) -> None:
        super().__init__(message)
        self.sensitive = sensitive


@dataclass(frozen=True, slots=True)
class Outcome:
    """What a driver reports back for one step: how it found the target, in words."""

    found_by: str | None = None
    note: str | None = None
    sensitive: bool = False  # the value went into a password field: mask it everywhere


@dataclass(slots=True)
class PageEvidence:
    """Problems the surface reported while the scenario ran."""

    console_errors: list[str] = field(default_factory=list)
    failed_requests: list[str] = field(default_factory=list)
    page_errors: list[str] = field(default_factory=list)


class Driver(Protocol):
    name: str

    def perform(self, step: Step, value: str | None) -> Outcome:
        """Carry out one step. ``value`` is already resolved (secrets read from the
        environment). Raise ``StepFailed`` when an expectation is not met."""
        ...

    def screenshot(self, path: Path, secrets: frozenset[str] = frozenset()) -> bool:
        """Save the screen, hiding every rendered copy of ``secrets``. Return False (and save
        nothing) when a secret is on screen and cannot be hidden for certain."""
        ...

    def current_location(self) -> str: ...

    def evidence(self) -> PageEvidence: ...

    def close(self) -> None: ...
