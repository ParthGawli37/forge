"""The Today page over HTTP: watched repositories, what happened, and the checklist.

Owners only: this is one person's work feed, not something other members should read. It is
deliberately not offered as a capability to connected AI clients.
"""

import uuid
from datetime import datetime, timedelta
from typing import Annotated, Literal, Self

from fastapi import APIRouter, Depends, Query, Request, Response, status
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from forge_app.monitor.github import repo_name
from forge_app.monitor.poller import GitHubPoller, github_state
from forge_app.platform.auth.dependencies import DbSession
from forge_app.platform.workspaces.context import OwnerCtx
from forge_core.errors import InvalidError
from forge_core.monitor import service as monitor
from forge_core.monitor.service import MAX_TITLE, ChecklistRow

router = APIRouter(prefix="/w/{workspace_id}/monitor", tags=["monitor"])

MAX_PERIOD = timedelta(days=31)


def get_poller(request: Request) -> GitHubPoller:
    poller: GitHubPoller = request.app.state.github_poller
    return poller


PollerDep = Annotated[GitHubPoller, Depends(get_poller)]


class SourceRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    kind: str
    name: str
    status: Literal["waiting", "ok", "partial", "error"]
    last_error: str | None
    checked_until: datetime | None


class ItemRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    source_id: uuid.UUID
    kind: str
    action: str
    title: str
    body: str
    author: str
    url: str
    topic: str
    reason: str
    occurred_at: datetime


class LineRead(BaseModel):
    id: uuid.UUID
    title: str
    due_at: datetime | None
    done_at: datetime | None
    created_at: datetime
    item: ItemRead | None

    @classmethod
    def of(cls, row: ChecklistRow) -> Self:
        return cls(
            id=row.line.id,
            title=row.line.title,
            due_at=row.line.due_at,
            done_at=row.line.done_at,
            created_at=row.line.created_at,
            item=ItemRead.model_validate(row.item) if row.item else None,
        )


class TodayRead(BaseModel):
    github: Literal["ready", "needs_local_mode", "needs_token", "bad_token"]
    sources: list[SourceRead]
    checklist: list[LineRead]
    items: list[ItemRead]
    total_items: int


class SourceCreate(BaseModel):
    repo: str = Field(min_length=1, max_length=300)


class LineCreate(BaseModel):
    title: str = Field(min_length=1, max_length=MAX_TITLE)
    due_at: AwareDatetime | None = None
    item_id: uuid.UUID | None = None


class LineUpdate(BaseModel):
    done: bool


@router.get("", response_model=TodayRead)
async def today(
    ctx: OwnerCtx,
    db: DbSession,
    request: Request,
    since: Annotated[AwareDatetime, Query(description="Start of the period, with a UTC offset")],
    until: Annotated[AwareDatetime, Query(description="End of the period, not included")],
) -> TodayRead:
    if not timedelta(0) < until - since <= MAX_PERIOD:
        raise InvalidError("Choose a period of up to 31 days.")
    items, total = await monitor.list_items(db, ctx.workspace_id, since, until)
    return TodayRead.model_validate(
        {
            "github": github_state(request.app.state.settings),
            "sources": [
                SourceRead.model_validate(s)
                for s in await monitor.list_sources(db, ctx.workspace_id)
            ],
            "checklist": [
                LineRead.of(row)
                for row in await monitor.list_checklist(db, ctx.workspace_id, since)
            ],
            "items": [ItemRead.model_validate(i) for i in items],
            "total_items": total,
        }
    )


@router.post("/sources", response_model=SourceRead, status_code=status.HTTP_201_CREATED)
async def watch_repo(
    ctx: OwnerCtx, db: DbSession, poller: PollerDep, body: SourceCreate
) -> SourceRead:
    source = await monitor.add_source(
        db, ctx.workspace_id, ctx.user.id, "github", repo_name(body.repo)
    )
    poller.wake()
    return SourceRead.model_validate(source)


@router.post("/sources/{source_id}/check", response_model=SourceRead)
async def check_source(
    ctx: OwnerCtx, db: DbSession, poller: PollerDep, source_id: uuid.UUID
) -> SourceRead:
    source = await monitor.check_now(db, ctx.workspace_id, source_id)
    poller.wake()
    return SourceRead.model_validate(source)


@router.delete("/sources/{source_id}", status_code=status.HTTP_204_NO_CONTENT)
async def stop_watching(ctx: OwnerCtx, db: DbSession, source_id: uuid.UUID) -> Response:
    await monitor.remove_source(db, ctx.workspace_id, source_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/checklist", response_model=LineRead, status_code=status.HTTP_201_CREATED)
async def add_line(ctx: OwnerCtx, db: DbSession, body: LineCreate) -> LineRead:
    row = await monitor.add_line(
        db, ctx.workspace_id, body.title, due_at=body.due_at, watch_item_id=body.item_id
    )
    return LineRead.of(row)


@router.patch("/checklist/{line_id}", response_model=LineRead)
async def tick(ctx: OwnerCtx, db: DbSession, line_id: uuid.UUID, body: LineUpdate) -> LineRead:
    return LineRead.of(await monitor.set_done(db, ctx.workspace_id, line_id, body.done))


@router.delete("/checklist/{line_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_line(ctx: OwnerCtx, db: DbSession, line_id: uuid.UUID) -> Response:
    await monitor.remove_line(db, ctx.workspace_id, line_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
