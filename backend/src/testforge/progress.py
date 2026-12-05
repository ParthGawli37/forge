"""TESTFORGE's part of activity tracking: which work earns XP, and the achievements.

Events are recorded inside the same transaction as the work (``forge_core.activity.record``
never commits), so the timeline can't claim work that was rolled back. One-off rewards carry a
dedupe key, so flipping a case draft -> ready -> draft -> ready pays out only once.

XP rules (agreed with the dashboard, 5 Dec 2026): project created 20, case created 10, case
first marked ready 30, "complete case" bonus 5 the first time every step has an expected
result. The agent runtime adds run succeeded 20 and approval approved 5.

Achievements are workspace-level (they describe the team's suite), except streaks, which are
the signed-in person's.
"""

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from forge_core import activity
from forge_core.activity import service as activity_service
from testforge.models import Priority, Project, TestCase, TestCaseStatus

XP_PROJECT_CREATED = 20
XP_CASE_CREATED = 10
XP_CASE_READY = 30
XP_CASE_COMPLETE = 5
SUBJECT_PROJECT = "tf_project"
SUBJECT_CASE = "tf_test_case"


def is_complete(steps: list[dict[str, Any]]) -> bool:
    """At least one step, and every step has an action and an expected result."""
    return bool(steps) and all(
        str(s.get("action", "")).strip() and str(s.get("expected", "")).strip() for s in steps
    )


async def project_created(db: AsyncSession, project: Project, user_id: uuid.UUID) -> None:
    await activity.record(
        db,
        workspace_id=project.workspace_id,
        user_id=user_id,
        kind="project.created",
        title=f"Created project {project.name}",
        subject_type=SUBJECT_PROJECT,
        subject_id=project.id,
        scope_id=project.id,
        xp=XP_PROJECT_CREATED,
        dedupe_key=f"project:{project.id}",
    )


async def case_created(db: AsyncSession, case: TestCase, user_id: uuid.UUID) -> None:
    await activity.record(
        db,
        workspace_id=case.workspace_id,
        user_id=user_id,
        kind="case.created",
        title=f"Wrote test case {case.title}",
        subject_type=SUBJECT_CASE,
        subject_id=case.id,
        scope_id=case.project_id,
        xp=XP_CASE_CREATED,
        dedupe_key=f"case:{case.id}",
    )
    await case_changed(db, case, user_id)


async def case_changed(
    db: AsyncSession, case: TestCase, user_id: uuid.UUID, *, edited: bool = False
) -> None:
    """Award the one-off milestones a case may have just reached; log a plain edit (0 XP)."""
    common: dict[str, Any] = {
        "workspace_id": case.workspace_id,
        "user_id": user_id,
        "subject_type": SUBJECT_CASE,
        "subject_id": case.id,
        "scope_id": case.project_id,
    }
    if edited:
        await activity.record(db, kind="case.updated", title=f"Edited {case.title}", **common)
    if case.status == TestCaseStatus.READY:
        await activity.record(
            db,
            kind="case.ready",
            title=f"Marked ready: {case.title}",
            xp=XP_CASE_READY,
            dedupe_key=f"ready:{case.id}",
            **common,
        )
    if is_complete(case.steps):
        await activity.record(
            db,
            kind="case.complete",
            title=f"Every step has an expected result: {case.title}",
            xp=XP_CASE_COMPLETE,
            dedupe_key=f"complete:{case.id}",
            **common,
        )


@dataclass(frozen=True)
class SuiteStats:
    projects: int = 0
    cases: int = 0
    ready: int = 0
    active: int = 0
    complete: int = 0
    risky: int = 0
    risky_ready: int = 0


async def suite_stats(db: AsyncSession, workspace_id: uuid.UUID) -> SuiteStats:
    projects = await db.scalar(
        select(func.count()).select_from(Project).where(Project.workspace_id == workspace_id)
    )
    rows = await db.execute(
        select(TestCase.status, TestCase.priority, TestCase.steps).where(
            TestCase.workspace_id == workspace_id
        )
    )
    cases = ready = active = complete = risky = risky_ready = 0
    for status, priority, steps in rows:
        cases += 1
        ready += status == TestCaseStatus.READY
        if status == TestCaseStatus.DEPRECATED:
            continue
        active += 1
        complete += is_complete(steps)
        if priority in (Priority.HIGH, Priority.CRITICAL):
            risky += 1
            risky_ready += status == TestCaseStatus.READY
    return SuiteStats(int(projects or 0), cases, ready, active, complete, risky, risky_ready)


@dataclass(frozen=True)
class Achievement:
    id: str
    title: str
    detail: str
    earned: bool
    current: int
    target: int


def achievements(s: SuiteStats, streak: int) -> list[Achievement]:
    """Same ids and rules as the dashboard's achievements.ts. ``current``/``target`` drive a
    "3 of 5" hint; they are capped so a finished badge reads "5 of 5"."""

    def a(
        id_: str, title: str, detail: str, earned: bool, current: int, target: int
    ) -> Achievement:
        return Achievement(id_, title, detail, earned, min(current, target), target)

    return [
        a(
            "launch",
            "Mission launched",
            "Create your first project.",
            s.projects >= 1,
            s.projects,
            1,
        ),
        a(
            "first-case",
            "First test written",
            "Write your first test case.",
            s.cases >= 1,
            s.cases,
            1,
        ),
        a(
            "ready-5",
            "Ready for launch",
            "Get 5 test cases ready to run.",
            s.ready >= 5,
            s.ready,
            5,
        ),
        a(
            "proven",
            "Every step proven",
            "At least 5 active cases, all with an expected result for every step.",
            s.active >= 5 and s.complete == s.active,
            s.complete,
            max(5, s.active),
        ),
        a(
            "risk-tamer",
            "Risk tamer",
            "Every high and critical case is ready.",
            s.risky > 0 and s.risky_ready == s.risky,
            s.risky_ready,
            max(s.risky, 1),
        ),
        a(
            "ready-25",
            "Release guardian",
            "Get 25 test cases ready to run.",
            s.ready >= 25,
            s.ready,
            25,
        ),
        a("streak-3", "On a roll", "Work in FORGE three days in a row.", streak >= 3, streak, 3),
        a("streak-7", "Week warrior", "Work in FORGE seven days in a row.", streak >= 7, streak, 7),
    ]


@dataclass(frozen=True)
class Progress:
    xp: int
    level: int
    rank: str
    level_xp: int
    next_level_xp: int
    streak: int
    stats: SuiteStats
    achievements: list[Achievement]


async def progress(
    db: AsyncSession, workspace_id: uuid.UUID, user_id: uuid.UUID, tz: ZoneInfo
) -> Progress:
    xp = await activity_service.total_xp(db, workspace_id, user_id)
    level = activity.level_for(xp)
    days = await activity_service.active_days(db, workspace_id, user_id, tz)
    streak = activity.streak_days(days, datetime.now(tz).date())
    stats = await suite_stats(db, workspace_id)
    return Progress(
        xp=xp,
        level=level,
        rank=activity.rank_for(level),
        level_xp=activity.level_start(level),
        next_level_xp=activity.level_start(level + 1),
        streak=streak,
        stats=stats,
        achievements=achievements(stats, streak),
    )
