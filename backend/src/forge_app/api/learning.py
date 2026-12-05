"""The QA Learning Lab over HTTP: missions, graded attempts and skill progress (ADR 0025)."""

from datetime import datetime
from typing import Any, Literal

from fastapi import APIRouter, status
from pydantic import BaseModel, Field

from forge_app.platform.auth.dependencies import DbSession
from forge_app.platform.workspaces.context import WorkspaceCtx
from testforge import learning_service
from testforge.learning.missions import Mission

router = APIRouter(prefix="/w/{workspace_id}/learning", tags=["learning"])


class MissionSummaryRead(BaseModel):
    id: str
    title: str
    skill: str
    level: Literal["beginner", "intermediate"]
    summary: str
    attempts: int
    best_score: int | None
    passed: bool


class CriterionRead(BaseModel):
    name: str
    points: int
    max_points: int
    feedback: str


class AttemptRead(BaseModel):
    id: str
    score: int
    passed: bool
    criteria: list[CriterionRead]
    answers: dict[str, Any]
    created_at: datetime


class MissionRead(MissionSummaryRead):
    scenario: str
    task: str
    hints: list[str]
    article: str
    form: str
    data: dict[str, Any]
    best_attempt: AttemptRead | None


class AttemptCreate(BaseModel):
    answers: dict[str, Any] = Field(max_length=20)


class AttemptResultRead(AttemptRead):
    xp_awarded: int
    pass_mark: int


class SkillRead(BaseModel):
    skill: str
    level: int
    passed: int
    total: int


class LearningProgressRead(BaseModel):
    missions_passed: int
    missions_total: int
    skills: list[SkillRead]


def _summary(s: learning_service.MissionStatus) -> dict[str, Any]:
    m: Mission = s.mission
    return {
        "id": m.id,
        "title": m.title,
        "skill": m.skill,
        "level": m.level,
        "summary": m.summary,
        "attempts": s.attempts,
        "best_score": s.best_score,
        "passed": s.passed,
    }


def _attempt(a: Any) -> dict[str, Any]:
    return {
        "id": str(a.id),
        "score": a.score,
        "passed": a.passed,
        "criteria": a.criteria,
        "answers": a.answers,
        "created_at": a.created_at,
    }


@router.get("/missions", response_model=list[MissionSummaryRead])
async def list_missions(ctx: WorkspaceCtx, db: DbSession) -> list[MissionSummaryRead]:
    rows = await learning_service.list_missions(db, ctx.workspace_id, ctx.user.id)
    return [MissionSummaryRead(**_summary(s)) for s in rows]


@router.get("/missions/{mission_id}", response_model=MissionRead)
async def get_mission(ctx: WorkspaceCtx, db: DbSession, mission_id: str) -> MissionRead:
    m = learning_service.mission(mission_id)
    status_ = next(
        s
        for s in await learning_service.list_missions(db, ctx.workspace_id, ctx.user.id)
        if s.mission.id == m.id
    )
    best = await learning_service.best_attempt(db, ctx.workspace_id, ctx.user.id, m.id)
    return MissionRead(
        **_summary(status_),
        scenario=m.scenario,
        task=m.task,
        hints=list(m.hints),
        article=m.article,
        form=m.form,
        data=m.data,
        best_attempt=AttemptRead(**_attempt(best)) if best else None,
    )


@router.post(
    "/missions/{mission_id}/attempts",
    response_model=AttemptResultRead,
    status_code=status.HTTP_201_CREATED,
)
async def submit_attempt(
    ctx: WorkspaceCtx, db: DbSession, mission_id: str, body: AttemptCreate
) -> AttemptResultRead:
    result = await learning_service.submit(
        db, ctx.workspace_id, ctx.user.id, mission_id, body.answers
    )
    return AttemptResultRead(**_attempt(result.attempt), xp_awarded=result.xp_awarded, pass_mark=70)


@router.get("/progress", response_model=LearningProgressRead)
async def learning_progress(ctx: WorkspaceCtx, db: DbSession) -> LearningProgressRead:
    missions = await learning_service.list_missions(db, ctx.workspace_id, ctx.user.id)
    skills = await learning_service.skills(db, ctx.workspace_id, ctx.user.id)
    return LearningProgressRead(
        missions_passed=sum(1 for s in missions if s.passed),
        missions_total=len(missions),
        skills=[
            SkillRead(skill=s.skill, level=s.level, passed=s.passed, total=s.total) for s in skills
        ],
    )
