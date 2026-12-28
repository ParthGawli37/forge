"""The daily chat exports: the user's name in chats, a reminder, and what the last ones brought."""

import uuid
from datetime import UTC, datetime, time
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from forge_core.errors import ConflictError
from forge_core.monitor.models import ChatInbox, WatchSource

MAX_RESULTS = 10


async def get(db: AsyncSession, workspace_id: uuid.UUID) -> ChatInbox | None:
    box: ChatInbox | None = await db.scalar(
        select(ChatInbox).where(ChatInbox.workspace_id == workspace_id)
    )
    return box


async def set_up(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
    *,
    me: str,
    zone: str,
    remind_at: time | None,
) -> ChatInbox:
    box = await get(db, workspace_id)
    if box is None:
        box = ChatInbox(workspace_id=workspace_id, created_by=user_id, results=[])
        db.add(box)
    box.me, box.zone, box.remind_at = me, zone, remind_at
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise ConflictError(
            "Another workspace on this PC already reads the Inbox folder."
        ) from None
    return box


async def turn_off(db: AsyncSession, workspace_id: uuid.UUID) -> None:
    if (box := await get(db, workspace_id)) is not None:
        await db.delete(box)
        await db.commit()


async def names_in(db: AsyncSession, workspace_id: uuid.UUID, chat: str) -> str:
    """The user's names in a chat that was read before."""
    me: str | None = await db.scalar(
        select(WatchSource.me).where(
            WatchSource.workspace_id == workspace_id,
            WatchSource.kind == "whatsapp",
            WatchSource.name == chat,
        )
    )
    return me or ""


def success(
    name: str, *, read: int, asked: int, unsure: int, files: int, notes: list[str]
) -> dict[str, Any]:
    counts = {"read": read, "asked": asked, "unsure": unsure, "files": files}
    return {**_result(name), **counts, "notes": notes}


def failure(name: str, error: str) -> dict[str, Any]:
    return {**_result(name), "error": error}


def _result(name: str) -> dict[str, Any]:
    return {
        "name": name[:200],
        "at": datetime.now(UTC).isoformat(),
        "error": "",
        "read": 0,
        "asked": 0,
        "unsure": 0,
        "files": 0,
        "notes": [],
    }


async def add_result(
    db: AsyncSession, workspace_id: uuid.UUID, result: dict[str, Any], *, file: str = ""
) -> None:
    """``file``: the name it had, under which an earlier failure may be listed."""
    box = await db.scalar(
        select(ChatInbox)
        .where(ChatInbox.workspace_id == workspace_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if box is None:
        return
    # The newest result of a chat or a file replaces the one before it.
    others = [r for r in box.results if r["name"] not in (result["name"], file)]
    box.results = [result, *others][:MAX_RESULTS]
    if not result["error"]:
        box.read_at = datetime.now(UTC)
    await db.commit()
