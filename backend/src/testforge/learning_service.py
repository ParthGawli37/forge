"""Learning Lab use cases: list missions with the learner's best result, grade an attempt,
and summarise skills from evidence (passed missions), per user (ADR 0025).

Passing a mission the first time earns XP once (a dedupe key per user and mission), so
retrying is encouraged but never farmed.
"""

import uuid
from collections import defaultdict
from dataclasses import dataclass
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from forge_core import activity
from forge_core.errors import NotFoundError
from testforge.learning.grading import Grade
from testforge.learning.missions import BY_ID, MISSIONS, Mission
from testforge.models import LearningAttempt

XP_MISSION_PASSED = 25
SUBJECT = "tf_learning_mission"
_NAMESPACE = uuid.UUID("6d1f4a52-3c1e-4c8a-9a51-1f0a3b7c9e10")


@dataclass(frozen=True)
class MissionStatus:
    mission: Mission
    attempts: int
    best_score: int | None
    passed: bool


@dataclass(frozen=True)
class AttemptResult:
    attempt: LearningAttempt
    grade: Grade
    xp_awarded: int


@dataclass(frozen=True)
class SkillLevel:
    skill: str
    level: int  # best score on the skill's missions, 0 to 100
    passed: int
    total: int


def mission(mission_id: str) -> Mission:
    found = BY_ID.get(mission_id)
    if found is None:
        raise NotFoundError("Mission not found.")
    return found


async def _stats(
    db: AsyncSession, workspace_id: uuid.UUID, user_id: uuid.UUID
) -> dict[str, tuple[int, int, bool]]:
    rows = await db.execute(
        select(
            LearningAttempt.mission_id,
            func.count(),
            func.max(LearningAttempt.score),
            func.bool_or(LearningAttempt.passed),
        )
        .where(LearningAttempt.workspace_id == workspace_id, LearningAttempt.user_id == user_id)
        .group_by(LearningAttempt.mission_id)
    )
    return {m: (int(n), int(best), bool(ok)) for m, n, best, ok in rows}


async def list_missions(
    db: AsyncSession, workspace_id: uuid.UUID, user_id: uuid.UUID
) -> list[MissionStatus]:
    stats = await _stats(db, workspace_id, user_id)
    out = []
    for m in MISSIONS:
        n, best, ok = stats.get(m.id, (0, -1, False))
        out.append(MissionStatus(m, n, best if n else None, ok))
    return out


async def best_attempt(
    db: AsyncSession, workspace_id: uuid.UUID, user_id: uuid.UUID, mission_id: str
) -> LearningAttempt | None:
    mission(mission_id)
    return await db.scalar(
        select(LearningAttempt)
        .where(
            LearningAttempt.workspace_id == workspace_id,
            LearningAttempt.user_id == user_id,
            LearningAttempt.mission_id == mission_id,
        )
        .order_by(LearningAttempt.score.desc(), LearningAttempt.created_at.desc())
        .limit(1)
    )


async def submit(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
    mission_id: str,
    answers: dict[str, Any],
) -> AttemptResult:
    m = mission(mission_id)
    grade = m.grade(answers)
    attempt = LearningAttempt(
        workspace_id=workspace_id,
        user_id=user_id,
        mission_id=m.id,
        answers=answers,
        score=grade.score,
        passed=grade.passed,
        criteria=[
            {"name": c.name, "points": c.points, "max_points": c.max_points, "feedback": c.feedback}
            for c in grade.criteria
        ],
    )
    db.add(attempt)
    await db.flush()
    xp = 0
    if grade.passed:
        already = await db.scalar(
            select(func.count()).where(
                LearningAttempt.workspace_id == workspace_id,
                LearningAttempt.user_id == user_id,
                LearningAttempt.mission_id == m.id,
                LearningAttempt.passed.is_(True),
                LearningAttempt.id != attempt.id,
            )
        )
        xp = 0 if already else XP_MISSION_PASSED
    await activity.record(
        db,
        workspace_id=workspace_id,
        user_id=user_id,
        kind="learning.passed" if grade.passed else "learning.attempted",
        title=f"{'Passed' if grade.passed else 'Tried'} mission: {m.title} ({grade.score}%)",
        subject_type=SUBJECT,
        subject_id=uuid.uuid5(_NAMESPACE, m.id),
        xp=xp,
        dedupe_key=f"mission:{m.id}:{user_id}" if xp else None,
    )
    await db.commit()
    await db.refresh(attempt)
    return AttemptResult(attempt, grade, xp)


async def skills(db: AsyncSession, workspace_id: uuid.UUID, user_id: uuid.UUID) -> list[SkillLevel]:
    """Evidence-based: a skill's level is the best score on its missions; passed counts them."""
    stats = await _stats(db, workspace_id, user_id)
    by_skill: dict[str, list[Mission]] = defaultdict(list)
    for m in MISSIONS:
        by_skill[m.skill].append(m)
    out = []
    for skill, missions in by_skill.items():
        scores = [stats[m.id][1] for m in missions if m.id in stats]
        out.append(
            SkillLevel(
                skill=skill,
                level=max(scores) if scores else 0,
                passed=sum(1 for m in missions if stats.get(m.id, (0, 0, False))[2]),
                total=len(missions),
            )
        )
    return out
