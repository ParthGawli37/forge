"""Keeps the checklist and one list in the user's task app in step.

Each open line becomes one task there. ``task_done`` remembers what both sides last agreed on, so
a later difference shows which side changed. The app itself is reached by the host, not here.
"""

import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import func, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from forge_core.errors import NotFoundError
from forge_core.monitor.models import ChecklistItem, TaskList, WatchItem, WatchSource

BATCH = 30


@dataclass(frozen=True, slots=True)
class Outgoing:
    """A line that has no task yet, with what it was made from."""

    line: ChecklistItem
    item: WatchItem | None
    source: WatchSource | None


async def get_list(db: AsyncSession, workspace_id: uuid.UUID) -> TaskList | None:
    found: TaskList | None = await db.scalar(
        select(TaskList).where(TaskList.workspace_id == workspace_id)
    )
    return found


async def connect(
    db: AsyncSession, workspace_id: uuid.UUID, list_id: str, name: str, *, with_text: bool
) -> TaskList:
    """Send this workspace's open lines to a list, in place of any list chosen before."""
    values = {
        "list_id": list_id,
        "name": name[:200],
        "with_text": with_text,
        "synced_at": None,
        "last_error": None,
        "next_sync_at": func.now(),
    }
    await db.execute(
        insert(TaskList)
        .values(workspace_id=workspace_id, **values)
        .on_conflict_do_update(index_elements=["workspace_id"], set_=values)
    )
    await db.commit()
    found = await get_list(db, workspace_id)
    if found is None:  # pragma: no cover - written just above
        raise NotFoundError("No task list is connected.")
    await db.refresh(found)
    return found


async def disconnect(db: AsyncSession, workspace_id: uuid.UUID) -> None:
    """Stops sending. The tasks stay in the app, and their lines still link to them."""
    if (found := await get_list(db, workspace_id)) is not None:
        await db.delete(found)
        await db.commit()


async def sync_soon(db: AsyncSession, workspace_id: uuid.UUID) -> None:
    await db.execute(
        update(TaskList)
        .where(TaskList.workspace_id == workspace_id)
        .values(next_sync_at=func.now())
    )
    await db.commit()


async def finish_sync(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    list_id: str,
    *,
    synced_at: datetime | None,
    error: str | None,
) -> None:
    """``synced_at`` stays where it was after an error, so the next sync reads that period again."""
    values: dict[str, object] = {"last_error": error[:300] if error else None}
    if synced_at is not None:
        values["synced_at"] = synced_at
    await db.execute(
        update(TaskList)
        .where(TaskList.workspace_id == workspace_id, TaskList.list_id == list_id)
        .values(**values)
    )
    await db.commit()


async def has_tasks(db: AsyncSession, workspace_id: uuid.UUID, list_id: str) -> bool:
    found = await db.scalar(
        select(ChecklistItem.id)
        .where(
            ChecklistItem.workspace_id == workspace_id,
            ChecklistItem.task_list_id == list_id,
            ChecklistItem.task_id.is_not(None),
        )
        .limit(1)
    )
    return found is not None


async def apply_changes(
    db: AsyncSession, workspace_id: uuid.UUID, list_id: str, done: Mapping[str, bool]
) -> None:
    """Tick or reopen the lines whose task was closed or reopened in the app."""
    if not done:
        return
    lines = await db.scalars(
        select(ChecklistItem)
        .where(
            ChecklistItem.workspace_id == workspace_id,
            ChecklistItem.task_list_id == list_id,
            ChecklistItem.task_id.in_(list(done)),
        )
        .with_for_update()
    )
    for line in lines:
        there = done[line.task_id or ""]
        if there == line.task_done:
            continue
        line.task_done = there
        if there != (line.done_at is not None):
            line.done_at = func.now() if there else None
    await db.commit()


async def changed_here(
    db: AsyncSession, workspace_id: uuid.UUID, list_id: str
) -> list[tuple[uuid.UUID, str, bool]]:
    """(line, task, done) for lines ticked or reopened in FORGE since both sides agreed."""
    done = ChecklistItem.done_at.is_not(None)
    rows = await db.execute(
        select(ChecklistItem.id, ChecklistItem.task_id, done)
        .where(
            ChecklistItem.workspace_id == workspace_id,
            ChecklistItem.task_list_id == list_id,
            ChecklistItem.task_id.is_not(None),
            ChecklistItem.task_done != done,
        )
        .order_by(ChecklistItem.created_at)
        .limit(BATCH)
    )
    return [(line_id, task_id or "", bool(is_done)) for line_id, task_id, is_done in rows]


async def agreed(db: AsyncSession, workspace_id: uuid.UUID, line_id: uuid.UUID, done: bool) -> None:
    await _set(db, workspace_id, line_id, task_done=done)


async def task_gone(db: AsyncSession, workspace_id: uuid.UUID, line_id: uuid.UUID) -> None:
    """The task was deleted in the app. The line stays here and is not sent again."""
    await _set(db, workspace_id, line_id, task_id=None, task_url="")


async def to_send(db: AsyncSession, workspace_id: uuid.UUID, list_id: str) -> Sequence[Outgoing]:
    rows = await db.execute(
        select(ChecklistItem, WatchItem, WatchSource)
        .outerjoin(WatchItem, WatchItem.id == ChecklistItem.watch_item_id)
        .outerjoin(WatchSource, WatchSource.id == WatchItem.source_id)
        .where(
            ChecklistItem.workspace_id == workspace_id,
            ChecklistItem.done_at.is_(None),
            or_(
                ChecklistItem.task_list_id.is_(None),
                ChecklistItem.task_list_id != list_id,
            ),
        )
        .order_by(ChecklistItem.created_at, ChecklistItem.id)
        .limit(BATCH)
    )
    return [Outgoing(line, item, source) for line, item, source in rows]


async def sending(db: AsyncSession, workspace_id: uuid.UUID, line_id: uuid.UUID) -> None:
    """Noted before the app is asked, so a lost answer leads to a look, not to a second task."""
    await _set(db, workspace_id, line_id, task_sent_at=func.now())


async def not_sent(db: AsyncSession, workspace_id: uuid.UUID, line_id: uuid.UUID) -> None:
    await _set(db, workspace_id, line_id, task_sent_at=None)


async def sent(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    line_id: uuid.UUID,
    list_id: str,
    task_id: str,
    url: str,
    *,
    done: bool = False,
) -> None:
    await _set(
        db,
        workspace_id,
        line_id,
        task_list_id=list_id,
        task_id=task_id,
        task_url=url,
        task_done=done,
        task_sent_at=None,
    )


async def _set(
    db: AsyncSession, workspace_id: uuid.UUID, line_id: uuid.UUID, **values: object
) -> None:
    await db.execute(
        update(ChecklistItem)
        .where(ChecklistItem.workspace_id == workspace_id, ChecklistItem.id == line_id)
        .values(**values)
    )
    await db.commit()
