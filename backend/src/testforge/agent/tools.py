"""Runtime tools and task methods for TESTFORGE.

Tasks:
- ``boundary_test_cases``: find the project, generate boundary-value cases for a numeric field,
  then (after approval) save them as draft test cases.
- ``pairwise_test_cases``: find the project, generate pairwise combinations as cases, then
  (after approval) save them as drafts.
"""

import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any

from forge_core.errors import InvalidError, NotFoundError
from forge_core.runtime import Effect, Method, PlannedStep, Tool, ToolEnv, ToolOutput
from testforge.agent.writer import SERVICE as WRITER
from testforge.agent.writer import SqlTestforgeWriter
from testforge.assistant.reader import SERVICE as READER
from testforge.assistant.reader import TestforgeReader
from testforge.techniques.boundaries import boundary_values, fmt
from testforge.techniques.pairwise import pairwise


def _reader(env: ToolEnv) -> TestforgeReader:
    service = env.service(READER)
    if not isinstance(service, TestforgeReader):
        raise TypeError("testforge reader missing")
    return service


def _decimal(value: Any, name: str) -> Decimal:
    try:
        return Decimal(str(value))
    except InvalidOperation:
        raise InvalidError(f"{name} must be a number.") from None


@dataclass(frozen=True)
class FindProject:
    name: str = "tf.find_project"
    description: str = "Find the project by name"
    effect: Effect = "read"

    async def run(self, env: ToolEnv, args: Mapping[str, Any]) -> ToolOutput:
        project = await _reader(env).find_project(str(args["project"]))
        if project is None:
            raise NotFoundError(f'There is no project called "{args["project"]}" here.')
        return ToolOutput(
            f"Found project {project.name}",
            {"project_id": str(project.id), "project": project.name},
        )


@dataclass(frozen=True)
class BoundaryCases:
    name: str = "tf.boundary_cases"
    description: str = "Design boundary-value test cases"
    effect: Effect = "read"

    async def run(self, env: ToolEnv, args: Mapping[str, Any]) -> ToolOutput:
        field = str(args["field"]).strip()[:80]
        low, high = _decimal(args["min"], "min"), _decimal(args["max"], "max")
        step = _decimal(args.get("step", 1), "step")
        cases = []
        for v in boundary_values(low, high, step, three_point=True):
            verdict = "is accepted" if v.valid else "is rejected with a clear message"
            cases.append(
                {
                    "title": f"{field}: {fmt(v.value)} ({v.reason}) {verdict}",
                    "steps": [
                        {
                            "action": f"Enter {fmt(v.value)} in {field} and submit",
                            "expected": (f"The value {verdict}"),
                        }
                    ],
                    "priority": "high" if not v.valid else "medium",
                }
            )
        return ToolOutput(f"Designed {len(cases)} boundary cases for {field}", {"cases": cases})


@dataclass(frozen=True)
class PairwiseCases:
    name: str = "tf.pairwise_cases"
    description: str = "Design pairwise combination test cases"
    effect: Effect = "read"

    async def run(self, env: ToolEnv, args: Mapping[str, Any]) -> ToolOutput:
        params = {str(k): [str(v) for v in vs] for k, vs in dict(args["parameters"]).items()}
        names, rows = pairwise(params)
        cases = [
            {
                "title": "Combination: "
                + ", ".join(f"{n}={v}" for n, v in zip(names, row, strict=True)),
                "preconditions": "; ".join(f"{n} is {v}" for n, v in zip(names, row, strict=True)),
                "steps": [{"action": "Run the main flow", "expected": "It works in this setup"}],
                "priority": "medium",
            }
            for row in rows
        ]
        return ToolOutput(f"Designed {len(cases)} pairwise cases", {"cases": cases})


@dataclass(frozen=True)
class CreateDraftCases:
    name: str = "tf.create_draft_cases"
    description: str = "Save these as draft test cases in the project"
    effect: Effect = "write_reversible"

    async def run(self, env: ToolEnv, args: Mapping[str, Any]) -> ToolOutput:
        writer = env.service(WRITER)
        if not isinstance(writer, SqlTestforgeWriter):
            raise TypeError("testforge writer missing")
        ids = await writer.create_draft_cases(uuid.UUID(str(args["project_id"])), args["cases"])
        return ToolOutput(
            f"Created {len(ids)} draft test cases",
            {"created": len(ids), "ids": [str(i) for i in ids]},
        )


def _require(params: Mapping[str, Any], *names: str) -> None:
    missing = [n for n in names if params.get(n) in (None, "", [], {})]
    if missing:
        raise InvalidError(f"Missing: {', '.join(missing)}.")


@dataclass(frozen=True)
class BoundaryTestCases:
    task: str = "boundary_test_cases"
    description: str = "Create boundary-value test cases for a numeric field"

    def decompose(self, params: Mapping[str, Any]) -> Sequence[PlannedStep]:
        _require(params, "project", "field", "min", "max")
        low, high = _decimal(params["min"], "min"), _decimal(params["max"], "max")
        if low > high:
            raise InvalidError(
                f"The minimum ({fmt(low)}) is greater than the maximum ({fmt(high)})."
            )
        return [
            PlannedStep("tf.find_project", {"project": params["project"]}, "where the cases go"),
            PlannedStep(
                "tf.boundary_cases",
                {
                    "field": params["field"],
                    "min": str(low),
                    "max": str(high),
                    "step": str(params.get("step", 1)),
                },
                "three-point boundary value analysis",
            ),
            PlannedStep(
                "tf.create_draft_cases",
                {"project_id": "$0.project_id", "cases": "$1.cases"},
                "drafts, so you can review them before use",
            ),
        ]


@dataclass(frozen=True)
class PairwiseTestCases:
    task: str = "pairwise_test_cases"
    description: str = "Create pairwise combination test cases"

    def decompose(self, params: Mapping[str, Any]) -> Sequence[PlannedStep]:
        _require(params, "project", "parameters")
        if not isinstance(params["parameters"], Mapping):
            raise InvalidError("parameters must map names to lists of values.")
        return [
            PlannedStep("tf.find_project", {"project": params["project"]}, "where the cases go"),
            PlannedStep(
                "tf.pairwise_cases", {"parameters": dict(params["parameters"])}, "all pairs"
            ),
            PlannedStep(
                "tf.create_draft_cases",
                {"project_id": "$0.project_id", "cases": "$1.cases"},
                "drafts, so you can review them before use",
            ),
        ]


def testforge_tools() -> list[Tool]:
    return [FindProject(), BoundaryCases(), PairwiseCases(), CreateDraftCases()]


def testforge_methods() -> list[Method]:
    return [BoundaryTestCases(), PairwiseTestCases()]
