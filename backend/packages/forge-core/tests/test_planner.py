"""Planner: decomposition, reference checks and resolution, without a database."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

import pytest

from forge_core.errors import InvalidError
from forge_core.runtime import PlannedStep, Planner, ToolEnv, ToolOutput
from forge_core.runtime.planner import resolve


@dataclass(frozen=True)
class Echo:
    name: str = "echo"
    description: str = "Echo"
    writes: bool = False

    async def run(self, env: ToolEnv, args: Mapping[str, Any]) -> ToolOutput:
        return ToolOutput("echoed", dict(args))


@dataclass(frozen=True)
class Twice:
    task: str = "twice"
    description: str = "Echo twice"
    forward: bool = False

    def decompose(self, params: Mapping[str, Any]) -> Sequence[PlannedStep]:
        if "x" not in params:
            raise InvalidError("Missing: x.")
        first = PlannedStep("echo", {"x": "$1.x" if self.forward else params["x"]})
        return [first, PlannedStep("echo", {"y": "$0.x"})]


def test_plan_decomposes_and_checks_preconditions() -> None:
    planner = Planner([Echo()], [Twice()])
    steps = planner.plan("twice", {"x": 1})
    assert [s.args for s in steps] == [{"x": 1}, {"y": "$0.x"}]
    with pytest.raises(InvalidError, match="Missing: x"):
        planner.plan("twice", {})
    with pytest.raises(InvalidError, match="Unknown task"):
        planner.plan("nope", {})


def test_a_step_cannot_refer_to_a_later_step() -> None:
    with pytest.raises(ValueError, match="later step"):
        Planner([Echo()], [Twice(forward=True)]).plan("twice", {"x": 1})


def test_resolve_replaces_references_and_rejects_missing_keys() -> None:
    assert resolve({"y": "$0.x", "z": "plain"}, [{"x": 5}]) == {"y": 5, "z": "plain"}
    with pytest.raises(InvalidError, match="no 'q'"):
        resolve({"y": "$0.q"}, [{"x": 5}])


def test_duplicate_tools_are_refused() -> None:
    with pytest.raises(ValueError, match="unique"):
        Planner([Echo(), Echo()], [])
