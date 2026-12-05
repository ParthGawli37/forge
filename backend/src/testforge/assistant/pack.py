"""QA skills: answer questions about the workspace's projects and test cases.

Training sentences write entities as ``{project}`` and ``{status}``; the engine replaces real
names with these placeholders before classifying, so one sentence covers every project.
"""

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from forge_core.engine import Skill, SkillResult, TurnContext
from testforge.assistant.design import design_skills
from testforge.assistant.reader import SERVICE, ProjectInfo, TestforgeReader
from testforge.models import Priority, TestCaseStatus

STATUSES = tuple(s.value for s in TestCaseStatus)
PRIORITIES = tuple(p.value for p in Priority)


def reader(ctx: TurnContext) -> TestforgeReader:
    service = ctx.service(SERVICE)
    if not isinstance(service, TestforgeReader):
        raise TypeError("The testforge service does not implement TestforgeReader")
    return service


@dataclass(frozen=True)
class _QaSkill:
    intent: str = ""
    description: str = ""
    examples: Sequence[str] = ()
    patterns: Sequence[re.Pattern[str]] = ()
    required_slots: Sequence[str] = ()
    training: Sequence[str] = ()
    vocabulary: Mapping[str, Sequence[str]] = field(
        default_factory=lambda: {"status": STATUSES, "priority": PRIORITIES}
    )

    def prompt_for(self, slot: str) -> str:
        return "Which project?" if slot == "project" else f"Which {slot}?"

    async def _project(self, ctx: TurnContext, name: str) -> ProjectInfo | None:
        return await reader(ctx).find_project(name)


def _focus(project: ProjectInfo) -> dict[str, dict[str, str]]:
    return {"project": {"value": project.name, "id": str(project.id)}}


def _not_found(name: str) -> SkillResult:
    return SkillResult(f'I can\'t find a project called "{name}" in this workspace.')


@dataclass(frozen=True)
class ListProjects(_QaSkill):
    intent: str = "tf_list_projects"
    description: str = "List the projects in this workspace"
    examples: Sequence[str] = ("list my projects",)
    training: Sequence[str] = (
        "list my projects",
        "what projects do i have",
        "show all projects",
        "which projects exist",
        "show me the projects in this workspace",
        "how many projects are there",
        "what are we testing",
        "projects",
    )

    async def run(self, ctx: TurnContext, slots: Mapping[str, str]) -> SkillResult:
        projects = await reader(ctx).projects()
        if not projects:
            return SkillResult(
                "This workspace has no projects yet. Create one on the Projects page."
            )
        names = "\n".join(f"- {p.name}" for p in projects)
        return SkillResult(f"This workspace has {len(projects)} project(s):\n{names}")


@dataclass(frozen=True)
class CountCases(_QaSkill):
    intent: str = "tf_count_cases"
    description: str = "Count test cases in a project, optionally by status"
    examples: Sequence[str] = ("how many ready test cases are in Checkout",)
    required_slots: Sequence[str] = ("project",)
    training: Sequence[str] = (
        "how many test cases in {project}",
        "how many {status} test cases does {project} have",
        "count the test cases for {project}",
        "number of test cases in {project}",
        "how many cases are in it",
        "how many tests does {project} have",
        "how many {status} cases are there in {project}",
        "count {status} tests",
        "how many test cases",
        "test case count for {project}",
    )

    async def run(self, ctx: TurnContext, slots: Mapping[str, str]) -> SkillResult:
        project = await self._project(ctx, slots["project"])
        if project is None:
            return _not_found(slots["project"])
        counts = await reader(ctx).case_counts(project.id)
        status = slots.get("status")
        if status:
            n = counts.get(status, 0)
            return SkillResult(
                f"{project.name} has {n} {status} test case(s).", focus=_focus(project)
            )
        total = sum(counts.values())
        detail = ", ".join(f"{n} {s}" for s, n in counts.items())
        return SkillResult(
            f"{project.name} has {total} test case(s): {detail}.", focus=_focus(project)
        )


@dataclass(frozen=True)
class ListCases(_QaSkill):
    intent: str = "tf_list_cases"
    description: str = "List test cases in a project"
    examples: Sequence[str] = ("show the draft test cases in Checkout",)
    required_slots: Sequence[str] = ("project",)
    training: Sequence[str] = (
        "show test cases in {project}",
        "list the {status} test cases for {project}",
        "what test cases does {project} have",
        "show me the cases in it",
        "which tests are {status} in {project}",
        "list tests for {project}",
        "show me {status} test cases",
        "display the test cases of {project}",
        "what are the test cases",
        "list its test cases",
    )

    async def run(self, ctx: TurnContext, slots: Mapping[str, str]) -> SkillResult:
        project = await self._project(ctx, slots["project"])
        if project is None:
            return _not_found(slots["project"])
        status = slots.get("status")
        cases = await reader(ctx).cases(project.id, status, limit=10)
        label = f"{status} " if status else ""
        if not cases:
            return SkillResult(f"{project.name} has no {label}test cases.", focus=_focus(project))
        lines = "\n".join(f"- {c.title} ({c.status}, {c.priority})" for c in cases)
        header = f"{status.capitalize()} test cases" if status else "Test cases"
        return SkillResult(
            f"{header} in {project.name} (up to 10):\n{lines}", focus=_focus(project)
        )


@dataclass(frozen=True)
class ProjectSummary(_QaSkill):
    intent: str = "tf_project_summary"
    description: str = "Summarise a project"
    examples: Sequence[str] = ("tell me about Checkout",)
    required_slots: Sequence[str] = ("project",)
    training: Sequence[str] = (
        "tell me about {project}",
        "summarise {project}",
        "summarize {project}",
        "give me an overview of {project}",
        "what is the status of {project}",
        "project summary for {project}",
        "how is {project} doing",
        "describe it",
        "what's the state of it",
        "where is {project} at",
        "progress of {project}",
        "is {project} healthy",
    )

    async def run(self, ctx: TurnContext, slots: Mapping[str, str]) -> SkillResult:
        project = await self._project(ctx, slots["project"])
        if project is None:
            return _not_found(slots["project"])
        counts = await reader(ctx).case_counts(project.id)
        total = sum(counts.values())
        ready = counts.get("ready", 0)
        share = f"{round(100 * ready / total)}%" if total else "0%"
        about = f" {project.description}." if project.description else ""
        return SkillResult(
            f"{project.name}:{about} {total} test case(s), {ready} ready ({share}), "
            f"{counts.get('draft', 0)} draft, {counts.get('deprecated', 0)} deprecated.",
            focus=_focus(project),
        )


@dataclass(frozen=True)
class TestforgePack:
    name: str = "testforge"
    skills: Sequence[Skill] = field(
        default_factory=lambda: [
            ListProjects(),
            CountCases(),
            ListCases(),
            ProjectSummary(),
            *design_skills(),
        ]
    )


def testforge_pack() -> TestforgePack:
    return TestforgePack()
