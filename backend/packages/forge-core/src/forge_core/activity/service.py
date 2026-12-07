"""Activity use cases. ``record`` never commits (it joins the caller's transaction, so an
event exists exactly when the work it describes was saved). The others are reads, plus
time-entry writes that commit."""

import uuid
from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from functools import cache
from importlib import resources
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from forge_core.activity.models import MAX_MINUTES, ActivityEvent, TimeEntry
from forge_core.errors import InvalidError, NotFoundError

MAX_RANGE_DAYS = 366
CATEGORIES = (
    "test design",
    "test execution",
    "exploratory testing",
    "bug reporting",
    "automation",
    "review",
    "learning",
    "meetings",
    "other",
)


async def record(
    db: AsyncSession,
    *,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
    kind: str,
    title: str,
    subject_type: str,
    subject_id: uuid.UUID,
    scope_id: uuid.UUID | None = None,
    xp: int = 0,
    dedupe_key: str | None = None,
    details: Mapping[str, Any] | None = None,
) -> None:
    """Add a timeline event. With ``dedupe_key``, a repeat is silently ignored (no double XP)."""
    stmt = insert(ActivityEvent).values(
        id=uuid.uuid4(),
        workspace_id=workspace_id,
        user_id=user_id,
        kind=kind,
        title=title[:300],
        subject_type=subject_type,
        subject_id=subject_id,
        scope_id=scope_id,
        xp=xp,
        dedupe_key=dedupe_key,
        details=dict(details or {}),
    )
    await db.execute(stmt.on_conflict_do_nothing(index_elements=["workspace_id", "dedupe_key"]))


@cache
def _zone_links() -> dict[str, str]:
    """Legacy zone name -> current name, from the IANA links in the ``tzdata`` package."""
    text = resources.files("tzdata.zoneinfo").joinpath("tzdata.zi").read_text(encoding="utf-8")
    links: dict[str, str] = {}
    for line in text.splitlines():
        parts = line.split()
        if len(parts) == 3 and parts[0] == "L":
            links[parts[2]] = parts[1]
    return links


def zone(name: str) -> ZoneInfo:
    """The zone for a browser-supplied IANA name, under its current name.

    Browsers still send legacy names (Chrome on Windows in India sends Asia/Calcutta). Slim
    Debian images, the API's and Postgres', no longer ship them, so the name is resolved to the
    current one (Asia/Kolkata) before Python or SQL sees it.
    """
    try:
        ZoneInfo(name)
        return ZoneInfo(_zone_links().get(name, name))
    except (ZoneInfoNotFoundError, ValueError):
        raise InvalidError(f"Unknown time zone {name!r}.") from None


@dataclass(frozen=True)
class EventFilter:
    user_id: uuid.UUID | None = None
    scope_id: uuid.UUID | None = None
    since: datetime | None = None
    until: datetime | None = None


def _filtered(workspace_id: uuid.UUID, f: EventFilter) -> Any:
    query = select(ActivityEvent).where(ActivityEvent.workspace_id == workspace_id)
    if f.user_id:
        query = query.where(ActivityEvent.user_id == f.user_id)
    if f.scope_id:
        query = query.where(ActivityEvent.scope_id == f.scope_id)
    if f.since:
        query = query.where(ActivityEvent.occurred_at >= f.since)
    if f.until:
        query = query.where(ActivityEvent.occurred_at < f.until)
    return query


async def list_events(
    db: AsyncSession, workspace_id: uuid.UUID, f: EventFilter, *, limit: int = 50
) -> Sequence[ActivityEvent]:
    rows = await db.scalars(
        _filtered(workspace_id, f).order_by(ActivityEvent.seq.desc()).limit(limit)
    )
    return list(rows)


async def total_xp(db: AsyncSession, workspace_id: uuid.UUID, user_id: uuid.UUID) -> int:
    value = await db.scalar(
        select(func.coalesce(func.sum(ActivityEvent.xp), 0)).where(
            ActivityEvent.workspace_id == workspace_id, ActivityEvent.user_id == user_id
        )
    )
    return int(value or 0)


async def active_days(
    db: AsyncSession, workspace_id: uuid.UUID, user_id: uuid.UUID, tz: ZoneInfo, *, days: int = 400
) -> set[date]:
    """Local dates (in ``tz``) with at least one activity event or time entry."""
    since = datetime.now(tz) - timedelta(days=days)
    local_day = func.date(func.timezone(tz.key, ActivityEvent.occurred_at))
    events = await db.scalars(
        select(local_day)
        .where(
            ActivityEvent.workspace_id == workspace_id,
            ActivityEvent.user_id == user_id,
            ActivityEvent.occurred_at >= since,
        )
        .distinct()
    )
    logged = await db.scalars(
        select(TimeEntry.day)
        .where(
            TimeEntry.workspace_id == workspace_id,
            TimeEntry.user_id == user_id,
            TimeEntry.day >= since.date(),
        )
        .distinct()
    )
    return set(events) | set(logged)


@dataclass
class DaySummary:
    day: date
    events: int = 0
    xp: int = 0
    minutes: int = 0
    by_kind: Counter[str] = field(default_factory=Counter)


async def summary(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    f: EventFilter,
    *,
    start: date,
    end: date,
    tz: ZoneInfo,
) -> list[DaySummary]:
    """One entry per local day from ``start`` to ``end`` inclusive, gaps included as zeros."""
    if end < start or (end - start).days >= MAX_RANGE_DAYS:
        raise InvalidError("Pick a range of 1 to 366 days.")
    since = datetime.combine(start, datetime.min.time(), tz)
    until = datetime.combine(end + timedelta(days=1), datetime.min.time(), tz)
    window = EventFilter(f.user_id, f.scope_id, since, until)
    days: dict[date, DaySummary] = defaultdict(lambda: DaySummary(date.min))
    for event in await db.scalars(_filtered(workspace_id, window)):
        d = event.occurred_at.astimezone(tz).date()
        entry = days[d]
        entry.events += 1
        entry.xp += event.xp
        entry.by_kind[event.kind] += 1
    entries = select(TimeEntry).where(
        TimeEntry.workspace_id == workspace_id, TimeEntry.day >= start, TimeEntry.day <= end
    )
    if f.user_id:
        entries = entries.where(TimeEntry.user_id == f.user_id)
    if f.scope_id:
        entries = entries.where(TimeEntry.scope_id == f.scope_id)
    for logged in await db.scalars(entries):
        days[logged.day].minutes += logged.minutes
    out = []
    cursor = start
    while cursor <= end:
        item = days.get(cursor) or DaySummary(cursor)
        item.day = cursor
        out.append(item)
        cursor += timedelta(days=1)
    return out


async def add_time_entry(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
    *,
    day: date,
    minutes: int,
    category: str,
    note: str,
    scope_id: uuid.UUID | None,
) -> TimeEntry:
    if not 0 < minutes <= MAX_MINUTES:
        raise InvalidError("Minutes must be between 1 and 1440.")
    if category not in CATEGORIES:
        raise InvalidError(f"Category must be one of: {', '.join(CATEGORIES)}.")
    entry = TimeEntry(
        workspace_id=workspace_id,
        user_id=user_id,
        scope_id=scope_id,
        day=day,
        minutes=minutes,
        category=category,
        note=note.strip()[:1000],
    )
    db.add(entry)
    await db.commit()
    await db.refresh(entry)
    return entry


async def list_time_entries(
    db: AsyncSession, workspace_id: uuid.UUID, user_id: uuid.UUID, *, limit: int = 50
) -> Sequence[TimeEntry]:
    rows = await db.scalars(
        select(TimeEntry)
        .where(TimeEntry.workspace_id == workspace_id, TimeEntry.user_id == user_id)
        .order_by(TimeEntry.day.desc(), TimeEntry.created_at.desc(), TimeEntry.id)
        .limit(limit)
    )
    return list(rows)


async def delete_time_entry(
    db: AsyncSession, workspace_id: uuid.UUID, user_id: uuid.UUID, entry_id: uuid.UUID
) -> None:
    """People delete only their own entries; anyone else's is reported as not found."""
    result = await db.execute(
        delete(TimeEntry).where(
            TimeEntry.workspace_id == workspace_id,
            TimeEntry.user_id == user_id,
            TimeEntry.id == entry_id,
        )
    )
    if not result.rowcount:  # type: ignore[attr-defined]
        raise NotFoundError("Time entry not found.")
    await db.commit()
