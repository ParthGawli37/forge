"""Which chats' alerts on the user's PC may be read. Chats are listed by name once they show one."""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from forge_core.errors import ConflictError, NotFoundError
from forge_core.monitor.models import ChatAlerts

MAX_CHATS = 200
GAP = timedelta(minutes=3)  # the PC reports every minute
MAX_GAPS = 10
KEEP_GAPS = timedelta(days=7)


async def get(
    db: AsyncSession, workspace_id: uuid.UUID, *, lock: bool = False
) -> ChatAlerts | None:
    query = select(ChatAlerts).where(ChatAlerts.workspace_id == workspace_id)
    found: ChatAlerts | None = await db.scalar(query.with_for_update() if lock else query)
    return found


async def set_up(
    db: AsyncSession, workspace_id: uuid.UUID, user_id: uuid.UUID, me: str
) -> ChatAlerts:
    setup = await get(db, workspace_id, lock=True)
    if setup is None:
        setup = ChatAlerts(workspace_id=workspace_id, created_by=user_id, chats=[])
        db.add(setup)
    setup.me = me
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise ConflictError("Another workspace on this PC already reads the alerts.") from None
    return setup


async def turn_off(db: AsyncSession, workspace_id: uuid.UUID) -> None:
    if (setup := await get(db, workspace_id)) is not None:
        await db.delete(setup)
        await db.commit()


def picked(setup: ChatAlerts) -> set[str]:
    return {c["name"] for c in setup.chats if c["picked"]}


async def heard(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    names: dict[str, tuple[bool, datetime]],
    *,
    link_open: bool,
    last_alert_at: datetime | None,
) -> ChatAlerts | None:
    """Book that the PC is looking, and list chats that showed an alert for the first time."""
    setup = await get(db, workspace_id, lock=True)
    if setup is None:
        return None
    now = datetime.now(UTC)
    known = {c["name"] for c in setup.chats}
    new = [
        {"name": name, "group": group, "picked": False, "at": at.isoformat()}
        for name, (group, at) in names.items()
        if name not in known
    ]
    if new:
        chats = [*setup.chats, *new]
        while len(chats) > MAX_CHATS and (old := next((c for c in chats if not c["picked"]), None)):
            chats.remove(old)
        setup.chats = chats
    if link_open:
        if setup.seen_at is not None and now - setup.seen_at > GAP and (missed := picked(setup)):
            gap = {
                "since": setup.seen_at.isoformat(),
                "until": now.isoformat(),
                "chats": sorted(missed),
            }
            setup.gaps = [*_recent_gaps(setup, now), gap][-MAX_GAPS:]
        setup.seen_at = now
    setup.heard_at = now
    setup.link_open = link_open
    if last_alert_at is not None and last_alert_at <= now + timedelta(minutes=1):
        setup.last_alert_at = max(last_alert_at, setup.last_alert_at or last_alert_at)
    await db.commit()
    await db.refresh(setup)
    return setup


def _recent_gaps(setup: ChatAlerts, now: datetime) -> list[dict[str, Any]]:
    return [g for g in setup.gaps if now - datetime.fromisoformat(g["until"]) < KEEP_GAPS]


async def filled(db: AsyncSession, workspace_id: uuid.UUID, name: str) -> None:
    """An export of this chat was read, so its messages from the gaps are here."""
    setup = await get(db, workspace_id, lock=True)
    if setup is None or not setup.gaps:
        return
    gaps = [{**g, "chats": [c for c in g["chats"] if c != name]} for g in setup.gaps]
    setup.gaps = [g for g in gaps if g["chats"]]
    await db.commit()


async def forget_gaps(db: AsyncSession, workspace_id: uuid.UUID) -> ChatAlerts:
    setup = await get(db, workspace_id, lock=True)
    if setup is None:
        raise NotFoundError("Alerts are not read.")
    setup.gaps = []
    await db.commit()
    return setup


async def pick(db: AsyncSession, workspace_id: uuid.UUID, name: str, value: bool) -> ChatAlerts:
    setup = await get(db, workspace_id, lock=True)
    if setup is None or name not in {c["name"] for c in setup.chats}:
        raise NotFoundError("Chat not found.")
    setup.chats = [{**c, "picked": value} if c["name"] == name else c for c in setup.chats]
    await db.commit()
    return setup
