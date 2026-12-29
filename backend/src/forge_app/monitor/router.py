"""The Today page over HTTP: watched repositories and chats, what happened, and the checklist.

Owners only: this is one person's work feed, not something other members should read. It is
deliberately not offered as a capability to connected AI clients.
"""

import uuid
from collections.abc import Sequence
from datetime import datetime, time, timedelta
from typing import Annotated, Literal, Self
from urllib.parse import quote
from zoneinfo import ZoneInfo

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    Query,
    Request,
    Response,
    UploadFile,
    status,
)
from fastapi.responses import FileResponse
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator

from forge_app import limits
from forge_app.monitor import alerts, chats, phone
from forge_app.monitor.clickup import ClickUpSync, clickup_state
from forge_app.monitor.github import repo_name
from forge_app.monitor.poller import GitHubPoller, github_state
from forge_app.platform.auth.dependencies import DbSession
from forge_app.platform.workspaces.context import OwnerCtx
from forge_app.settings import Settings
from forge_core.errors import InvalidError, NotFoundError
from forge_core.monitor import alerts as chat_alerts
from forge_core.monitor import inbox, tasks, triage
from forge_core.monitor import service as monitor
from forge_core.monitor.models import WatchFile, WatchItem
from forge_core.monitor.service import MAX_TITLE, ChecklistRow

router = APIRouter(prefix="/w/{workspace_id}/monitor", tags=["monitor"])

MAX_PERIOD = timedelta(days=31)
# As the body-size middleware sees it.
CHAT_UPLOAD_PATH = r"/api/v1/w/[0-9a-fA-F-]{36}/monitor/chats"


def get_poller(request: Request) -> GitHubPoller:
    poller: GitHubPoller = request.app.state.github_poller
    return poller


def get_settings(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    return settings


def get_clickup(request: Request) -> ClickUpSync:
    sync: ClickUpSync = request.app.state.clickup
    return sync


ClickUpDep = Annotated[ClickUpSync, Depends(get_clickup)]
PollerDep = Annotated[GitHubPoller, Depends(get_poller)]
SettingsDep = Annotated[Settings, Depends(get_settings)]


class SourceRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    kind: str
    name: str
    me: str
    status: Literal["waiting", "ok", "partial", "error"]
    last_error: str | None
    checked_until: datetime | None


class FileRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    name: str
    path: str
    size: int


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
    due_at: datetime | None
    occurred_at: datetime
    file: FileRead | None = None

    @classmethod
    def of(cls, item: WatchItem, files: dict[uuid.UUID, WatchFile]) -> Self:
        read = cls.model_validate(item)
        if file := files.get(item.id):
            read.file = FileRead.model_validate(file)
        return read


class LineRead(BaseModel):
    id: uuid.UUID
    title: str
    due_at: datetime | None
    done_at: datetime | None
    created_at: datetime
    # The ClickUp task made from this line; empty when there is none.
    task_url: str
    item: ItemRead | None

    @classmethod
    def of(cls, row: ChecklistRow, files: dict[uuid.UUID, WatchFile] | None = None) -> Self:
        return cls(
            id=row.line.id,
            title=row.line.title,
            due_at=row.line.due_at,
            done_at=row.line.done_at,
            created_at=row.line.created_at,
            task_url=row.line.task_url,
            item=ItemRead.of(row.item, files or {}) if row.item else None,
        )


class TaskListRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    list_id: str
    name: str
    with_text: bool
    last_error: str | None
    synced_at: datetime | None


class TaskListConnect(BaseModel):
    link: str = Field(min_length=1, max_length=500)
    with_text: bool


class ExportResult(BaseModel):
    """What one chat export brought, or why it could not be read."""

    name: str
    at: datetime
    error: str
    read: int
    asked: int
    unsure: int
    files: int
    notes: list[str]


class InboxRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    me: str
    remind_at: time | None
    read_at: datetime | None
    results: list[ExportResult]


class InboxSetUp(BaseModel):
    me: str = Field(min_length=1, max_length=200)
    timezone: str = Field(max_length=64)
    remind_at: time | None = None

    @field_validator("remind_at")
    @classmethod
    def _local(cls, value: time | None) -> time | None:
        return value.replace(tzinfo=None) if value else None


class PhoneRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    me: str
    seen_at: datetime | None
    backup_at: datetime | None
    backup_note: str
    created_at: datetime


class PhoneConnect(BaseModel):
    me: str = Field(min_length=1, max_length=200)


class PhoneConnected(BaseModel):
    phone: PhoneRead
    code: str
    qr: str  # an image, as a data: address


class AlertChat(BaseModel):
    name: str
    group: bool
    picked: bool


class AlertGap(BaseModel):
    since: datetime
    until: datetime
    chats: list[str]  # no export of these was read since


class AlertsRead(BaseModel):
    me: str
    status: Literal["listening", "link_closed", "off"]
    seen_at: datetime | None  # when FORGE last looked
    last_alert_at: datetime | None  # from any app on the phone
    gaps: list[AlertGap]  # newest first
    chats: list[AlertChat]


class AlertsSetUp(BaseModel):
    me: str = Field(min_length=1, max_length=200)


class AlertChatPick(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    picked: bool


class TodayRead(BaseModel):
    clickup: Literal["ready", "needs_local_mode", "needs_token", "bad_token"]
    task_list: TaskListRead | None
    github: Literal["ready", "needs_local_mode", "needs_token", "bad_token"]
    chats: Literal["ready", "needs_local_mode", "needs_folder"]
    inbox: InboxRead | None
    alerts: AlertsRead | None
    phone: Literal["ready", "needs_local_mode", "needs_setup"]
    phones: list[PhoneRead]
    sources: list[SourceRead]
    checklist: list[LineRead]
    # Items FORGE isn't sure about, waiting for the owner to keep or dismiss them.
    unsure: list[ItemRead]
    total_unsure: int
    items: list[ItemRead]
    total_items: int


class ImportRead(BaseModel):
    source: SourceRead
    read: int
    asked: int
    unsure: int
    known: int
    too_old: int
    files: int
    notes: list[str]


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
    settings: SettingsDep,
    since: Annotated[AwareDatetime, Query(description="Start of the period, with a UTC offset")],
    until: Annotated[AwareDatetime, Query(description="End of the period, not included")],
) -> TodayRead:
    if not timedelta(0) < until - since <= MAX_PERIOD:
        raise InvalidError("Choose a period of up to 31 days.")
    items, total = await monitor.list_items(db, ctx.workspace_id, since, until)
    target = await tasks.get_list(db, ctx.workspace_id)
    box = await inbox.get(db, ctx.workspace_id)
    listens = await chat_alerts.get(db, ctx.workspace_id)
    unsure, total_unsure = await monitor.list_open(db, ctx.workspace_id)
    checklist = await monitor.list_checklist(db, ctx.workspace_id, since)
    shown = [*items, *unsure, *(row.item for row in checklist if row.item)]
    files = await monitor.files_of(db, ctx.workspace_id, [i.id for i in shown])
    return TodayRead.model_validate(
        {
            "github": github_state(settings),
            "clickup": clickup_state(settings),
            "task_list": TaskListRead.model_validate(target) if target else None,
            "chats": chats.chats_state(settings),
            "inbox": InboxRead.model_validate(box) if box else None,
            "alerts": alerts.state_of(listens) if listens else None,
            "phone": phone.phone_state(settings),
            "phones": [
                PhoneRead.model_validate(p) for p in await monitor.list_phones(db, ctx.workspace_id)
            ],
            "sources": [
                SourceRead.model_validate(s)
                for s in await monitor.list_sources(db, ctx.workspace_id)
            ],
            "checklist": [LineRead.of(row, files) for row in checklist],
            "unsure": [ItemRead.of(i, files) for i in unsure],
            "total_unsure": total_unsure,
            "items": [ItemRead.of(i, files) for i in items],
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
async def stop_watching(
    ctx: OwnerCtx, db: DbSession, settings: SettingsDep, source_id: uuid.UUID
) -> Response:
    await chats.remove_chat(db, settings, ctx.workspace_id, source_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.put("/task-list", response_model=TaskListRead)
async def connect_task_list(
    ctx: OwnerCtx, db: DbSession, clickup: ClickUpDep, body: TaskListConnect
) -> TaskListRead:
    """From now on, every open checklist line becomes a task in this ClickUp list."""
    number, info = await clickup.look_up(body.link)
    target = await tasks.connect(db, ctx.workspace_id, number, info.name, with_text=body.with_text)
    clickup.wake()
    return TaskListRead.model_validate(target)


@router.post("/task-list/sync", status_code=status.HTTP_204_NO_CONTENT)
async def sync_task_list(ctx: OwnerCtx, db: DbSession, clickup: ClickUpDep) -> Response:
    await tasks.sync_soon(db, ctx.workspace_id)
    clickup.wake()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.delete("/task-list", status_code=status.HTTP_204_NO_CONTENT)
async def disconnect_task_list(ctx: OwnerCtx, db: DbSession) -> Response:
    await tasks.disconnect(db, ctx.workspace_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/search", response_model=list[ItemRead])
async def search(
    ctx: OwnerCtx, db: DbSession, q: Annotated[str, Query(min_length=1, max_length=200)]
) -> list[ItemRead]:
    items: Sequence[WatchItem] = await monitor.search(db, ctx.workspace_id, q)
    files = await monitor.files_of(db, ctx.workspace_id, [i.id for i in items])
    return [ItemRead.of(i, files) for i in items]


@router.post("/items/{item_id}/dismiss", status_code=status.HTTP_204_NO_CONTENT)
async def dismiss(ctx: OwnerCtx, db: DbSession, item_id: uuid.UUID) -> Response:
    await monitor.dismiss(db, ctx.workspace_id, item_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


def _zone(name: str) -> ZoneInfo:
    try:
        return ZoneInfo(name)
    except (KeyError, ValueError, OSError):
        raise InvalidError("Unknown time zone.") from None


@router.put("/inbox", response_model=InboxRead)
async def set_up_inbox(
    ctx: OwnerCtx, db: DbSession, settings: SettingsDep, body: InboxSetUp
) -> InboxRead:
    """From now on, FORGE reads the chat exports put in the Inbox folder and deletes them there."""
    if chats.chats_state(settings) == "needs_local_mode":
        raise InvalidError("Chats can be read only when FORGE runs on your own computer.")
    names = triage.split_names(body.me)
    if not names:
        raise InvalidError("Write your name as it appears in your chats.")
    box = await inbox.set_up(
        db,
        ctx.workspace_id,
        ctx.user.id,
        me=", ".join(names),
        zone=_zone(body.timezone).key,
        remind_at=body.remind_at,
    )
    await db.refresh(box)
    return InboxRead.model_validate(box)


@router.delete("/inbox", status_code=status.HTTP_204_NO_CONTENT)
async def turn_off_inbox(ctx: OwnerCtx, db: DbSession) -> Response:
    await inbox.turn_off(db, ctx.workspace_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/chats", response_model=ImportRead)
async def import_chat(
    ctx: OwnerCtx,
    db: DbSession,
    clickup: ClickUpDep,
    settings: SettingsDep,
    file: Annotated[UploadFile, File(description="WhatsApp's own chat export, .zip or .txt")],
    me: Annotated[str, Form(max_length=200, description="Your names in the chat, with commas")],
    timezone: Annotated[str, Form(max_length=64, description="IANA name, such as Asia/Kolkata")],
    name: Annotated[str, Form(max_length=200)] = "",
) -> ImportRead:
    if chats.chats_state(settings) == "needs_local_mode":
        raise InvalidError("Chats can be imported only when FORGE runs on your own computer.")
    limits.uploads_by_user.hit(str(ctx.user.id))
    zone = _zone(timezone)
    done = await chats.import_chat(
        db,
        settings,
        ctx.workspace_id,
        ctx.user.id,
        file.file,
        name=chats.chat_name(name, file.filename or ""),
        me=me,
        zone=zone,
    )
    clickup.wake()
    return ImportRead(
        source=SourceRead.model_validate(done.source),
        read=done.read,
        asked=done.asked,
        unsure=done.unsure,
        known=done.known,
        too_old=done.too_old,
        files=done.files,
        notes=done.notes,
    )


@router.put("/alerts", response_model=AlertsRead)
async def read_alerts(
    ctx: OwnerCtx, db: DbSession, settings: SettingsDep, body: AlertsSetUp
) -> AlertsRead:
    if not settings.local_mode:
        raise InvalidError("Alerts can be read only when FORGE runs on your own computer.")
    names = triage.split_names(body.me)
    if not names:
        raise InvalidError("Write your name as others see it in WhatsApp.")
    setup = await chat_alerts.set_up(db, ctx.workspace_id, ctx.user.id, ", ".join(names))
    return AlertsRead.model_validate(alerts.state_of(setup))


@router.put("/alerts/chats", response_model=AlertsRead)
async def pick_alert_chat(ctx: OwnerCtx, db: DbSession, body: AlertChatPick) -> AlertsRead:
    setup = await chat_alerts.pick(db, ctx.workspace_id, body.name, body.picked)
    return AlertsRead.model_validate(alerts.state_of(setup))


@router.delete("/alerts/gaps", response_model=AlertsRead)
async def forget_alert_gaps(ctx: OwnerCtx, db: DbSession) -> AlertsRead:
    setup = await chat_alerts.forget_gaps(db, ctx.workspace_id)
    return AlertsRead.model_validate(alerts.state_of(setup))


@router.delete("/alerts", status_code=status.HTTP_204_NO_CONTENT)
async def ignore_alerts(ctx: OwnerCtx, db: DbSession, request: Request) -> Response:
    await chat_alerts.turn_off(db, ctx.workspace_id)
    request.app.state.recent_alerts.forget(ctx.workspace_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/phones", response_model=PhoneConnected, status_code=status.HTTP_201_CREATED)
async def connect_phone(
    ctx: OwnerCtx, db: DbSession, settings: SettingsDep, response: Response, body: PhoneConnect
) -> PhoneConnected:
    """The code is shown once. It lets the phone add messages here, and nothing else."""
    added, code = await phone.connect(settings, db, ctx.workspace_id, ctx.user.id, body.me)
    response.headers["Cache-Control"] = "no-store"
    return PhoneConnected(phone=PhoneRead.model_validate(added), code=code, qr=phone.qr_image(code))


@router.delete("/phones/{phone_id}", status_code=status.HTTP_204_NO_CONTENT)
async def disconnect_phone(ctx: OwnerCtx, db: DbSession, phone_id: uuid.UUID) -> Response:
    await monitor.remove_phone(db, ctx.workspace_id, phone_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/files/{file_id}", response_class=FileResponse)
async def open_file(
    ctx: OwnerCtx, db: DbSession, settings: SettingsDep, file_id: uuid.UUID
) -> FileResponse:
    file = await monitor.get_file(db, ctx.workspace_id, file_id)
    saved = chats.folder(settings)
    path = saved.find(file.path) if saved else None
    if path is None:
        raise NotFoundError("That file is no longer in your FORGE folder.")
    return FileResponse(
        path,
        media_type="application/octet-stream",
        headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{quote(file.name)}",
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "default-src 'none'; sandbox",
        },
    )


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
