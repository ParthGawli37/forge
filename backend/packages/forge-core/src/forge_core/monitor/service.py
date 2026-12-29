"""Use cases of the daily monitor. Every query filters by workspace; RLS checks it again."""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import defer

from forge_core.errors import ConflictError, InvalidError, NotFoundError
from forge_core.monitor.models import (
    ChecklistItem,
    Phone,
    SeenMessage,
    WatchFile,
    WatchItem,
    WatchSource,
)
from forge_core.monitor.secrets import hide

MAX_SOURCES = 20
MAX_PHONES = 3
MAX_ITEMS = 500
MAX_CHECKLIST = 500
MAX_TITLE = 300
MAX_BODY = 4000
MAX_OPEN = 100
MAX_FOUND = 200
MAX_FILE_TEXT = 200_000
# Answers of the same kind before FORGE follows them.
HABIT = 3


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
    due_at: datetime | None = None
    # Ask the user first ("Check these") instead of adding a checklist line.
    unsure: bool = False


@dataclass(frozen=True, slots=True)
class ChecklistRow:
    line: ChecklistItem
    item: WatchItem | None


@dataclass(frozen=True, slots=True)
class NewFile:
    external_id: str  # of the item it came with
    name: str
    path: str
    size: int
    text: str = ""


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
                title=_text(hide(item.title), MAX_TITLE) or "(no title)",
                body=_text(hide(item.body), MAX_BODY),
                author=_text(item.author, 100),
                url=item.url if len(item.url) <= 500 else "",
                topic=_text(item.topic, 100),
                reason=_text(item.reason, 100),
                review="open" if item.reason and item.unsure else "",
                due_at=item.due_at,
                occurred_at=item.occurred_at,
            )
            .on_conflict_do_nothing(index_elements=["source_id", "external_id"])
            .returning(WatchItem.id)
        )
        if item_id is None:
            continue
        added += 1
        if item.reason and not item.unsure:
            db.add(
                ChecklistItem(
                    workspace_id=workspace_id,
                    watch_item_id=item_id,
                    title=_text(hide(item.todo or item.title), MAX_TITLE),
                    due_at=item.due_at,
                )
            )
    source.status = "partial" if note else "ok"
    source.last_error = _text(note, 300) if note else None
    if source.checked_until is None or checked_until > source.checked_until:
        source.checked_until = checked_until  # an older export doesn't move it back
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


async def list_open(db: AsyncSession, workspace_id: uuid.UUID) -> tuple[list[WatchItem], int]:
    """What FORGE wasn't sure about and the user hasn't answered, newest first; and how many."""
    where = (WatchItem.workspace_id == workspace_id, WatchItem.review == "open")
    total = await db.scalar(select(func.count()).select_from(WatchItem).where(*where))
    rows = await db.scalars(
        select(WatchItem)
        .where(*where)
        .order_by(WatchItem.occurred_at.desc(), WatchItem.id)
        .limit(MAX_OPEN)
    )
    return list(rows), int(total or 0)


async def dismiss(db: AsyncSession, workspace_id: uuid.UUID, item_id: uuid.UUID) -> None:
    item = await _item(db, workspace_id, item_id)
    if item.review == "open":
        item.review = "dismissed"
        await db.commit()


async def habits(
    db: AsyncSession, workspace_id: uuid.UUID, source_id: uuid.UUID
) -> dict[tuple[str, str], bool]:
    """How the user always answers a kind of unsure item: (author, reason) -> kept or not."""
    rows = await db.execute(
        select(
            WatchItem.author,
            WatchItem.reason,
            func.count().filter(WatchItem.review == "kept"),
            func.count().filter(WatchItem.review == "dismissed"),
        )
        .where(
            WatchItem.workspace_id == workspace_id,
            WatchItem.source_id == source_id,
            WatchItem.review.in_(("kept", "dismissed")),
        )
        .group_by(WatchItem.author, WatchItem.reason)
    )
    return {
        (author, reason): kept > 0
        for author, reason, kept, dismissed in rows
        if min(kept, dismissed) == 0 and max(kept, dismissed) >= HABIT
    }


async def search(db: AsyncSession, workspace_id: uuid.UUID, query: str) -> list[WatchItem]:
    """Items of any age holding every word, in their text, sender, topic or attached file."""
    words = query.replace("\x00", "").split()[:10]
    if not words:
        raise InvalidError("Write what to look for.")
    where = [WatchItem.workspace_id == workspace_id]
    for word in words:
        fields = (
            WatchItem.title,
            WatchItem.body,
            WatchItem.author,
            WatchItem.topic,
            WatchFile.name,
            WatchFile.text,
        )
        where.append(or_(*(f.icontains(word, autoescape=True) for f in fields)))
    rows = await db.scalars(
        select(WatchItem)
        .outerjoin(WatchFile, WatchFile.item_id == WatchItem.id)
        .where(*where)
        .order_by(WatchItem.occurred_at.desc(), WatchItem.id)
        .limit(MAX_FOUND)
    )
    return list(rows)


# ---- chats and their files ------------------------------------------------------------------


async def find_chat(db: AsyncSession, workspace_id: uuid.UUID, name: str) -> WatchSource | None:
    source: WatchSource | None = await db.scalar(
        select(WatchSource).where(
            WatchSource.workspace_id == workspace_id,
            WatchSource.kind == "whatsapp",
            WatchSource.name == name,
        )
    )
    return source


async def get_chat(
    db: AsyncSession, workspace_id: uuid.UUID, user_id: uuid.UUID, name: str, me: str
) -> WatchSource:
    """The chat with this name, added when it is new."""
    source = await find_chat(db, workspace_id, name)
    if source is None:
        source = await add_source(db, workspace_id, user_id, "whatsapp", name)
    if source.me != me:
        source.me = me
        await db.commit()
    return source


async def known_items(
    db: AsyncSession, workspace_id: uuid.UUID, source_id: uuid.UUID
) -> dict[str, bool]:
    """External id of every stored item of a source -> whether its file is saved."""
    rows = await db.execute(
        select(WatchItem.external_id, WatchFile.id)
        .outerjoin(WatchFile, WatchFile.item_id == WatchItem.id)
        .where(WatchItem.workspace_id == workspace_id, WatchItem.source_id == source_id)
    )
    return {external_id: file_id is not None for external_id, file_id in rows}


async def stored_since(
    db: AsyncSession, workspace_id: uuid.UUID, source_id: uuid.UUID, since: datetime
) -> list[WatchItem]:
    rows = await db.scalars(
        select(WatchItem).where(
            WatchItem.workspace_id == workspace_id,
            WatchItem.source_id == source_id,
            WatchItem.occurred_at >= since,
        )
    )
    return list(rows)


async def set_bodies(
    db: AsyncSession, workspace_id: uuid.UUID, bodies: dict[uuid.UUID, str]
) -> None:
    """Replace the text of stored items, after a source gave more of it."""
    for item_id, body in bodies.items():
        await db.execute(
            update(WatchItem)
            .where(WatchItem.workspace_id == workspace_id, WatchItem.id == item_id)
            .values(body=_text(hide(body), MAX_BODY))
        )
    await db.commit()


async def seen_messages(
    db: AsyncSession, workspace_id: uuid.UUID, source_id: uuid.UUID
) -> set[str]:
    rows = await db.scalars(
        select(SeenMessage.key).where(
            SeenMessage.workspace_id == workspace_id, SeenMessage.source_id == source_id
        )
    )
    return set(rows)


async def seen_in_alerts(
    db: AsyncSession, workspace_id: uuid.UUID, source_id: uuid.UUID
) -> set[str]:
    rows = await db.scalars(
        select(SeenMessage.key).where(
            SeenMessage.workspace_id == workspace_id,
            SeenMessage.source_id == source_id,
            SeenMessage.approximate,
        )
    )
    return set(rows)


async def mark_seen(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    source_id: uuid.UUID,
    messages: dict[str, datetime],
    *,
    forget_before: datetime,
    approximate: bool = False,
) -> None:
    """Remember fingerprints. Those of messages too old to be read again are dropped."""
    rows = [
        {
            "workspace_id": workspace_id,
            "source_id": source_id,
            "key": key,
            "sent_at": sent_at,
            "approximate": approximate,
        }
        for key, sent_at in messages.items()
    ]
    for start in range(0, len(rows), 1000):
        await db.execute(insert(SeenMessage).on_conflict_do_nothing(), rows[start : start + 1000])
    await db.execute(
        delete(SeenMessage).where(
            SeenMessage.workspace_id == workspace_id,
            SeenMessage.source_id == source_id,
            SeenMessage.sent_at < forget_before,
        )
    )
    await db.commit()


async def add_files(
    db: AsyncSession, workspace_id: uuid.UUID, source_id: uuid.UUID, files: Sequence[NewFile]
) -> list[str]:
    """Attach saved files to their items. Returns the paths that were not needed after all."""
    unused = []
    for file in files:
        item_id = await db.scalar(
            select(WatchItem.id).where(
                WatchItem.workspace_id == workspace_id,
                WatchItem.source_id == source_id,
                WatchItem.external_id == file.external_id,
            )
        )
        added = item_id and await db.scalar(
            insert(WatchFile)
            .values(
                id=uuid.uuid4(),
                workspace_id=workspace_id,
                item_id=item_id,
                name=_text(file.name, 200),
                path=file.path,
                size=file.size,
                text=_text(file.text, MAX_FILE_TEXT),
            )
            .on_conflict_do_nothing(index_elements=["item_id"])
            .returning(WatchFile.id)
        )
        if not added:
            unused.append(file.path)
    await db.commit()
    return unused


async def files_of(
    db: AsyncSession, workspace_id: uuid.UUID, item_ids: Sequence[uuid.UUID]
) -> dict[uuid.UUID, WatchFile]:
    rows = await db.scalars(
        select(WatchFile)
        .options(defer(WatchFile.text))
        .where(WatchFile.workspace_id == workspace_id, WatchFile.item_id.in_(item_ids))
    )
    return {file.item_id: file for file in rows}


async def get_file(db: AsyncSession, workspace_id: uuid.UUID, file_id: uuid.UUID) -> WatchFile:
    file = await db.scalar(
        select(WatchFile)
        .options(defer(WatchFile.text))
        .where(WatchFile.workspace_id == workspace_id, WatchFile.id == file_id)
    )
    if file is None:
        raise NotFoundError("That file doesn't exist.")
    return file


async def file_paths(db: AsyncSession, workspace_id: uuid.UUID, source_id: uuid.UUID) -> list[str]:
    rows = await db.scalars(
        select(WatchFile.path)
        .join(WatchItem, WatchItem.id == WatchFile.item_id)
        .where(WatchItem.workspace_id == workspace_id, WatchItem.source_id == source_id)
    )
    return list(rows)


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
        item = await _item(db, workspace_id, watch_item_id)
        due_at = due_at or item.due_at
        if item.review:
            item.review = "kept"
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


async def _item(db: AsyncSession, workspace_id: uuid.UUID, item_id: uuid.UUID) -> WatchItem:
    item = await db.scalar(
        select(WatchItem).where(WatchItem.workspace_id == workspace_id, WatchItem.id == item_id)
    )
    if item is None:
        raise NotFoundError("That item doesn't exist any more.")
    return item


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


# ---- the user's phone -----------------------------------------------------------------------


async def list_phones(db: AsyncSession, workspace_id: uuid.UUID) -> list[Phone]:
    rows = await db.scalars(
        select(Phone).where(Phone.workspace_id == workspace_id).order_by(Phone.created_at)
    )
    return list(rows)


async def add_phone(
    db: AsyncSession, workspace_id: uuid.UUID, user_id: uuid.UUID, me: str
) -> Phone:
    if len(await list_phones(db, workspace_id)) >= MAX_PHONES:
        raise ConflictError("Disconnect a phone you no longer use first.")
    phone = Phone(workspace_id=workspace_id, created_by=user_id, me=me)
    db.add(phone)
    await db.commit()
    return phone


async def remove_phone(db: AsyncSession, workspace_id: uuid.UUID, phone_id: uuid.UUID) -> None:
    phone = await get_phone(db, workspace_id, phone_id)
    if phone is None:
        raise NotFoundError("Phone not found.")
    await db.delete(phone)
    await db.commit()


async def get_phone(db: AsyncSession, workspace_id: uuid.UUID, phone_id: uuid.UUID) -> Phone | None:
    phone: Phone | None = await db.scalar(
        select(Phone).where(Phone.workspace_id == workspace_id, Phone.id == phone_id)
    )
    return phone


async def accept_delivery(
    db: AsyncSession, workspace_id: uuid.UUID, phone_id: uuid.UUID, counter: int
) -> bool:
    """Books a delivery. False when one with this number or a later one came before."""
    booked = await db.scalar(
        update(Phone)
        .where(Phone.workspace_id == workspace_id, Phone.id == phone_id, Phone.counter < counter)
        .values(counter=counter, seen_at=func.now())
        .returning(Phone.id)
    )
    await db.commit()
    return booked is not None


async def backup_read(
    db: AsyncSession, workspace_id: uuid.UUID, phone_id: uuid.UUID, note: str
) -> None:
    """The nightly backup was read (no note), or why not, or what is missing."""
    await db.execute(
        update(Phone)
        .where(Phone.workspace_id == workspace_id, Phone.id == phone_id)
        .values(backup_at=func.now(), backup_note=_text(note, 300))
    )
    await db.commit()
