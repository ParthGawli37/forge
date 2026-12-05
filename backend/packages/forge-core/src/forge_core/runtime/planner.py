"""HTN-lite planning: a task is decomposed by its method into an ordered list of tool steps.

A method checks its parameters (preconditions) and returns steps. A step's arguments may refer
to an earlier step's output as ``"$<step>.<key>"`` (e.g. ``"$0.project_id"``), resolved at
execution time. Plans are data, so a person can review one before anything runs.
"""

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol, runtime_checkable

from forge_core.errors import InvalidError
from forge_core.runtime.tools import Tool

REF = re.compile(r"^\$(\d+)\.([a-z_][a-z0-9_]*)$")
MAX_STEPS = 20


@dataclass(frozen=True, slots=True)
class PlannedStep:
    tool: str
    args: Mapping[str, Any] = field(default_factory=dict)
    why: str = ""  # shown to the approver


@runtime_checkable
class Method(Protocol):
    @property
    def task(self) -> str: ...
    @property
    def description(self) -> str: ...

    def decompose(self, params: Mapping[str, Any]) -> Sequence[PlannedStep]:
        """Raise InvalidError with a plain message when preconditions fail."""
        ...


class Planner:
    def __init__(self, tools: Sequence[Tool], methods: Sequence[Method]) -> None:
        self.tools = {t.name: t for t in tools}
        self.methods = {m.task: m for m in methods}
        if len(self.tools) != len(tools) or len(self.methods) != len(methods):
            raise ValueError("Tool names and method tasks must be unique")

    def plan(self, task: str, params: Mapping[str, Any]) -> list[PlannedStep]:
        method = self.methods.get(task)
        if method is None:
            raise InvalidError(f"Unknown task {task!r}.")
        steps = list(method.decompose(params))
        if not steps or len(steps) > MAX_STEPS:
            raise InvalidError("A plan needs between 1 and 20 steps.")
        for i, step in enumerate(steps):
            if step.tool not in self.tools:
                raise ValueError(f"Method {task} uses unknown tool {step.tool!r}")
            for value in step.args.values():
                ref = REF.match(value) if isinstance(value, str) else None
                if ref and int(ref.group(1)) >= i:
                    raise ValueError(f"Step {i} of {task} refers to a later step")
        return steps

    def tool(self, name: str) -> Tool:
        return self.tools[name]


def resolve(args: Mapping[str, Any], outputs: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Replace ``$n.key`` references with values from earlier steps' outputs."""
    resolved: dict[str, Any] = {}
    for key, value in args.items():
        ref = REF.match(value) if isinstance(value, str) else None
        if ref:
            source = outputs[int(ref.group(1))]
            if ref.group(2) not in source:
                raise InvalidError(f"Step output has no {ref.group(2)!r}.")
            resolved[key] = source[ref.group(2)]
        else:
            resolved[key] = value
    return resolved
