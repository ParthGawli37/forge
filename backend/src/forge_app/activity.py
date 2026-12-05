"""QA activity tracking over HTTP: the timeline, daily summaries, manual time entries and the
signed-in person's progress (XP, level, rank, streak, achievements).

Everyone in a workspace can read the workspace timeline and summaries (filter by person or
project). Time entries are listed and deleted only by the person who logged them.
"""

import uuid
from datetime import date, datetime, timedelta
from typing import Annotated, Any

from fastapi import APIRouter, Query, Response, status
from pydantic import BaseModel, ConfigDict, Field

from forge_app.platform.auth.dependencies import DbSession
from forge_app.platform.workspaces.context import WorkspaceCtx
from forge_core.activity import service as activity
from forge_core.errors import InvalidError
from testforge import progress as tf_progress
from testforge import service as tf_service

router = APIRouter(prefix="/w/{workspace_id}", tags=["activity"])

TzQuery = Annotated[str, Query(max_length=64, description="IANA time zone, e.g. Asia/Kolkata")]


class EventRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    seq: int
    user_id: uuid.UUID
    kind: str
    title: str
    subject_type: str
    subject_id: uuid.UUID
    project_id: uuid.UUID | None = Field(validation_alias="scope_id")
    xp: int
    occurred_at: datetime


class DayRead(BaseModel):
    day: date
    events: int
    xp: int
    minutes: int
    by_kind: dict[str, int]


class SummaryRead(BaseModel):
    start: date
    end: date
    time_zone: str
    days: list[DayRead]
    total_events: int
    total_xp: int
    total_minutes: int


class TimeEntryCreate(BaseModel):
    day: date
    minutes: int = Field(gt=0, le=1440)
    category: str = Field(min_length=1, max_length=40)
    note: str = Field(default="", max_length=1000)
    project_id: uuid.UUID | None = None


class TimeEntryRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    day: date
    minutes: int
    category: str
    note: str
    project_id: uuid.UUID | None = Field(validation_alias="scope_id")
    created_at: datetime


class AchievementRead(BaseModel):
    id: str
    title: str
    detail: str
    earned: bool
    current: int
    target: int


class ProgressRead(BaseModel):
    xp: int
    level: int
    rank: str
    level_xp: int = Field(description="XP at which the current level started")
    next_level_xp: int = Field(description="XP needed for the next level")
    streak: int = Field(description="Consecutive local days with activity")
    earned: list[str]
    achievements: list[AchievementRead]
    stats: dict[str, int]


def _parse_dt(value: datetime | None) -> datetime | None:
    if value is not None and value.tzinfo is None:
        raise InvalidError("Times need a time zone offset, e.g. 2026-12-05T10:00:00+05:30.")
    return value


@router.get("/activity", response_model=list[EventRead])
async def list_activity(
    ctx: WorkspaceCtx,
    db: DbSession,
    user_id: uuid.UUID | None = None,
    project_id: uuid.UUID | None = None,
    since: datetime | None = None,
    until: datetime | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> list[Any]:
    f = activity.EventFilter(user_id, project_id, _parse_dt(since), _parse_dt(until))
    return list(await activity.list_events(db, ctx.workspace_id, f, limit=limit))


@router.get("/activity/summary", response_model=SummaryRead)
async def activity_summary(
    ctx: WorkspaceCtx,
    db: DbSession,
    start: date | None = None,
    end: date | None = None,
    tz: TzQuery = "UTC",
    user_id: uuid.UUID | None = None,
    project_id: uuid.UUID | None = None,
) -> SummaryRead:
    """Per local day; defaults to the last 7 days ending today in ``tz``."""
    zone = activity.zone(tz)
    end = end or datetime.now(zone).date()
    start = start or end - timedelta(days=6)
    f = activity.EventFilter(user_id=user_id, scope_id=project_id)
    days = await activity.summary(db, ctx.workspace_id, f, start=start, end=end, tz=zone)
    return SummaryRead(
        start=start,
        end=end,
        time_zone=zone.key,
        days=[
            DayRead(day=d.day, events=d.events, xp=d.xp, minutes=d.minutes, by_kind=d.by_kind)
            for d in days
        ],
        total_events=sum(d.events for d in days),
        total_xp=sum(d.xp for d in days),
        total_minutes=sum(d.minutes for d in days),
    )


@router.get("/time-entries/categories", response_model=list[str])
async def time_categories(_: WorkspaceCtx) -> list[str]:
    return list(activity.CATEGORIES)


@router.get("/time-entries", response_model=list[TimeEntryRead])
async def list_time_entries(
    ctx: WorkspaceCtx, db: DbSession, limit: Annotated[int, Query(ge=1, le=200)] = 50
) -> list[Any]:
    return list(await activity.list_time_entries(db, ctx.workspace_id, ctx.user.id, limit=limit))


@router.post("/time-entries", response_model=TimeEntryRead, status_code=status.HTTP_201_CREATED)
async def add_time_entry(ctx: WorkspaceCtx, db: DbSession, body: TimeEntryCreate) -> Any:
    if body.project_id is not None:
        await tf_service.get_project(db, ctx.workspace_id, body.project_id)
    return await activity.add_time_entry(
        db,
        ctx.workspace_id,
        ctx.user.id,
        day=body.day,
        minutes=body.minutes,
        category=body.category,
        note=body.note,
        scope_id=body.project_id,
    )


@router.delete("/time-entries/{entry_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_time_entry(ctx: WorkspaceCtx, db: DbSession, entry_id: uuid.UUID) -> Response:
    await activity.delete_time_entry(db, ctx.workspace_id, ctx.user.id, entry_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/progress", response_model=ProgressRead)
async def my_progress(ctx: WorkspaceCtx, db: DbSession, tz: TzQuery = "UTC") -> ProgressRead:
    p = await tf_progress.progress(db, ctx.workspace_id, ctx.user.id, activity.zone(tz))
    s = p.stats
    return ProgressRead(
        xp=p.xp,
        level=p.level,
        rank=p.rank,
        level_xp=p.level_xp,
        next_level_xp=p.next_level_xp,
        streak=p.streak,
        earned=[a.id for a in p.achievements if a.earned],
        achievements=[AchievementRead(**a.__dict__) for a in p.achievements],
        stats={
            "projects": s.projects,
            "cases": s.cases,
            "ready": s.ready,
            "active": s.active,
            "complete": s.complete,
            "risky": s.risky,
            "risky_ready": s.risky_ready,
        },
    )
