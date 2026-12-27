"""Use cases of the daily monitor. Every query filters by workspace; RLS checks it again."""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import func, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from forge_core.errors import ConflictError, InvalidError, NotFoundError
from forge_core.monitor.models import ChecklistItem, WatchItem, WatchSource

MAX_SOURCES = 20
MAX_ITEMS = 500
MAX_CHECKLIST = 500
MAX_TITLE = 300
MAX_BODY = 4000


@dataclass(frozen=True, slots=True)
class NewItem:
    external_id: str
    kind: str
    action: str
    title: str
    occurred_at: datetime
    body: str = ""
    author: str = ""
    url: str = ""
    topic: str = ""
    reason: str = ""
    # The checklist line to add when the item needs the user.
    todo: str = ""


@dataclass(frozen=True, slots=True)
class ChecklistRow:
    line: ChecklistItem
    item: WatchItem | None


def _text(value: str, limit: int) -> str:
    value = value.replace("\x00", "").strip()  # Postgres text cannot hold NUL
    return value if len(value) <= limit else value[: limit - 1] + "…"


def _title(value: str) -> str:
    value = " ".join(value.replace("\x00", "").split())
    if not value:
        raise InvalidError("Write what needs doing.")
    if len(value) > MAX_TITLE:
        raise InvalidError(f"Keep it under {MAX_TITLE} characters.")
    return value


# ---- sources ----------------------------------------------------------------------------


async def list_sources(db: AsyncSession, workspace_id: uuid.UUID) -> list[WatchSource]:
    rows = await db.scalars(
        select(WatchSource)
        .where(WatchSource.workspace_id == workspace_id)
        .order_by(WatchSource.kind, WatchSource.name)
    )
    return list(rows)


async def get_source(
    db: AsyncSession, workspace_id: uuid.UUID, source_id: uuid.UUID
) -> WatchSource:
    source = await db.scalar(
        select(WatchSource).where(
            WatchSource.workspace_id == workspace_id, WatchSource.id == source_id
        )
    )
    if source is None:
        raise NotFoundError("FORGE isn't watching that.")
    return source


async def add_source(
    db: AsyncSession, workspace_id: uuid.UUID, user_id: uuid.UUID, kind: str, name: str
) -> WatchSource:
    if len(await list_sources(db, workspace_id)) >= MAX_SOURCES:
        raise InvalidError(f"FORGE can watch at most {MAX_SOURCES} sources.")
    source = WatchSource(workspace_id=workspace_id, kind=kind, name=name, created_by=user_id)
    db.add(source)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise ConflictError(f"FORGE is already watching {name}.") from None
    await db.refresh(source)
    return source


async def check_now(db: AsyncSession, workspace_id: uuid.UUID, source_id: uuid.UUID) -> WatchSource:
    source = await get_source(db, workspace_id, source_id)
    source.next_check_at = func.now()
    await db.commit()
    await db.refresh(source)
    return source


async def remove_source(db: AsyncSession, workspace_id: uuid.UUID, source_id: uuid.UUID) -> None:
    """Stops watching and deletes everything read from the source, checklist lines included."""
    await db.delete(await get_source(db, workspace_id, source_id))
    await db.commit()


async def record(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    source_id: uuid.UUID,
    items: Sequence[NewItem],
    *,
    checked_until: datetime,
    note: str | None = None,
) -> int:
    """Store what a check found. Items seen before are left alone. Returns how many are new.

    ``note`` marks the check as partial and says what is missing.
    """
    # Locked, so a source removed during the check stays removed.
    source = await db.scalar(
        select(WatchSource)
        .where(WatchSource.workspace_id == workspace_id, WatchSource.id == source_id)
        .with_for_update()
    )
    if source is None:
        return 0
    added = 0
    for item in items:
        item_id = await db.scalar(
            insert(WatchItem)
            .values(
                id=uuid.uuid4(),
                workspace_id=workspace_id,
                source_id=source_id,
                external_id=item.external_id,
                kind=item.kind,
                action=item.action,
                title=_text(item.title, MAX_TITLE) or "(no title)",
                body=_text(item.body, MAX_BODY),
                author=_text(item.author, 100),
                url=item.url if len(item.url) <= 500 else "",
                topic=_text(item.topic, 100),
                reason=_text(item.reason, 100),
                occurred_at=item.occurred_at,
            )
            .on_conflict_do_nothing(index_elements=["source_id", "external_id"])
            .returning(WatchItem.id)
        )
        if item_id is None:
            continue
        added += 1
        if item.reason:
            db.add(
                ChecklistItem(
                    workspace_id=workspace_id,
                    watch_item_id=item_id,
                    title=_text(item.todo or item.title, MAX_TITLE),
                )
            )
    source.status = "partial" if note else "ok"
    source.last_error = _text(note, 300) if note else None
    source.checked_until = checked_until
    await db.commit()
    return added


async def record_failure(
    db: AsyncSession, workspace_id: uuid.UUID, source_id: uuid.UUID, error: str
) -> None:
    """``checked_until`` stays where it was, so the next good check reads what this one missed."""
    await db.execute(
        update(WatchSource)
        .where(WatchSource.workspace_id == workspace_id, WatchSource.id == source_id)
        .values(status="error", last_error=_text(error, 300))
    )
    await db.commit()


# ---- what happened ------------------------------------------------------------------------


async def list_items(
    db: AsyncSession, workspace_id: uuid.UUID, since: datetime, until: datetime
) -> tuple[list[WatchItem], int]:
    """The newest items in a period (at most ``MAX_ITEMS``) and how many there are in all."""
    where = (
        WatchItem.workspace_id == workspace_id,
        WatchItem.occurred_at >= since,
        WatchItem.occurred_at < until,
    )
    total = await db.scalar(select(func.count()).select_from(WatchItem).where(*where))
    rows = await db.scalars(
        select(WatchItem)
        .where(*where)
        .order_by(WatchItem.occurred_at.desc(), WatchItem.id)
        .limit(MAX_ITEMS)
    )
    return list(rows), int(total or 0)


# ---- the checklist --------------------------------------------------------------------------


async def list_checklist(
    db: AsyncSession, workspace_id: uuid.UUID, done_since: datetime
) -> list[ChecklistRow]:
    """Every open line, soonest due first, then what was ticked off since ``done_since``."""
    rows = await db.execute(
        select(ChecklistItem, WatchItem)
        .outerjoin(WatchItem, WatchItem.id == ChecklistItem.watch_item_id)
        .where(
            ChecklistItem.workspace_id == workspace_id,
            or_(ChecklistItem.done_at.is_(None), ChecklistItem.done_at >= done_since),
        )
        .order_by(
            ChecklistItem.done_at.desc().nulls_first(),
            ChecklistItem.due_at.asc().nulls_last(),
            ChecklistItem.created_at.desc(),
            ChecklistItem.id,
        )
        .limit(MAX_CHECKLIST)
    )
    return [ChecklistRow(line, item) for line, item in rows]


async def add_line(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    title: str,
    *,
    due_at: datetime | None = None,
    watch_item_id: uuid.UUID | None = None,
) -> ChecklistRow:
    item = None
    if watch_item_id is not None:
        item = await db.scalar(
            select(WatchItem).where(
                WatchItem.workspace_id == workspace_id, WatchItem.id == watch_item_id
            )
        )
        if item is None:
            raise NotFoundError("That item doesn't exist any more.")
    line = ChecklistItem(
        workspace_id=workspace_id, watch_item_id=watch_item_id, title=_title(title), due_at=due_at
    )
    db.add(line)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise ConflictError("That is already on your checklist.") from None
    await db.refresh(line)
    return ChecklistRow(line, item)


async def _line(
    db: AsyncSession, workspace_id: uuid.UUID, line_id: uuid.UUID
) -> tuple[ChecklistItem, WatchItem | None]:
    row = (
        await db.execute(
            select(ChecklistItem, WatchItem)
            .outerjoin(WatchItem, WatchItem.id == ChecklistItem.watch_item_id)
            .where(ChecklistItem.workspace_id == workspace_id, ChecklistItem.id == line_id)
        )
    ).one_or_none()
    if row is None:
        raise NotFoundError("That checklist line doesn't exist.")
    return row[0], row[1]


async def set_done(
    db: AsyncSession, workspace_id: uuid.UUID, line_id: uuid.UUID, done: bool
) -> ChecklistRow:
    line, item = await _line(db, workspace_id, line_id)
    if done != (line.done_at is not None):
        line.done_at = func.now() if done else None
        await db.commit()
        await db.refresh(line)
    return ChecklistRow(line, item)


async def remove_line(db: AsyncSession, workspace_id: uuid.UUID, line_id: uuid.UUID) -> None:
    line, _ = await _line(db, workspace_id, line_id)
    await db.delete(line)
    await db.commit()
