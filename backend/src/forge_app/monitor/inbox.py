"""Reads chat exports the owner puts in ``Downloads\\Forge\\Inbox``, then deletes them there.

An export is deleted only after everything FORGE takes from it is stored. One that can't be read
stays where it is, with the reason on the Today page, and is tried again when the file changes.
"""

import asyncio
import contextlib
import logging
import re
import uuid
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import text

from forge_app.monitor import chats
from forge_app.monitor.files import INBOX
from forge_app.platform.db import set_workspace
from forge_app.settings import Settings
from forge_core.errors import DomainError
from forge_core.monitor import inbox

logger = logging.getLogger(__name__)

LOOK_EVERY_SECONDS = 5
TRY_AGAIN_SECONDS = 600
MAX_FILES = 200

_EXPORT = re.compile(r"\.(?:zip|txt)$", re.IGNORECASE)
_OWNER = text("SELECT workspace_id FROM core_chat_inbox_owner()")

# What tells whether a file changed: its size and when it was last written.
Stamp = tuple[int, int]


class InboxReader:
    def __init__(self, app_state: Any) -> None:
        self._state = app_state  # read on every use, so tests can swap the session factory
        self._task: asyncio.Task[None] | None = None
        self._seen: dict[str, Stamp] = {}
        self._leave: dict[str, tuple[Stamp, float | None]] = {}  # not again before this time

    async def run_once(self) -> int:
        """Read the exports that arrived completely. Returns how many were read."""
        settings: Settings = self._state.settings
        if chats.chats_state(settings) != "ready" or settings.files_dir is None:
            return 0
        async with self._state.sessionmaker() as db:
            owner = await db.scalar(_OWNER)
        if owner is None:
            return 0
        found = await asyncio.to_thread(_look, settings.files_dir / INBOX)
        # A file is still being copied until two looks in a row see the same one.
        ready = [path for path, stamp in found if self._seen.get(path.name) == stamp]
        stamps = {path.name: stamp for path, stamp in found}
        self._seen = stamps
        self._leave = {n: v for n, v in self._leave.items() if stamps.get(n) == v[0]}
        now = asyncio.get_running_loop().time()
        read = 0
        for path in ready:
            left = self._leave.get(path.name)
            if left and (left[1] is None or now < left[1]):
                continue
            read += await self._read(settings, owner, path, stamps[path.name])
        return read

    async def _read(
        self, settings: Settings, workspace_id: uuid.UUID, path: Path, at: Stamp
    ) -> int:
        error, again = "", None
        try:
            async with self._state.sessionmaker() as db:
                await set_workspace(db, str(workspace_id))
                box = await inbox.get(db, workspace_id)
                if box is None:
                    return 0
                name = chats.chat_name("", path.name)
                known = await inbox.names_in(db, workspace_id, name)
                with path.open("rb") as export:
                    await chats.import_chat(
                        db,
                        settings,
                        workspace_id,
                        box.created_by,
                        export,
                        name=name,
                        me=known or box.me,
                        zone=ZoneInfo(box.zone),
                        file=path.name,
                    )
        except DomainError as exc:
            error = str(exc)
        except Exception as exc:
            # Only the kind of error: its text could hold words from the chat.
            logger.error("chat_export_not_read", extra={"error": type(exc).__name__})
            error = "FORGE couldn't read this file. It will try again in 10 minutes."
            again = asyncio.get_running_loop().time() + TRY_AGAIN_SECONDS
        if not error:
            self._state.clickup.wake()
            if await asyncio.to_thread(_delete, path, at):
                return 1
            error = "FORGE read this export but couldn't delete it. You can delete it yourself."
        self._leave[path.name] = (at, again)
        async with self._state.sessionmaker() as db:
            await set_workspace(db, str(workspace_id))
            await inbox.add_result(db, workspace_id, inbox.failure(path.name, error))
        return 0

    def start(self) -> None:
        if self._task is None:
            self._task = asyncio.create_task(self._serve(), name="forge-inbox")

    async def stop(self) -> None:
        if self._task is not None:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
            self._task = None

    async def _serve(self) -> None:
        while True:
            try:
                await self.run_once()
            except Exception as error:
                logger.error("chat_inbox_failed", extra={"error": type(error).__name__})
            await asyncio.sleep(LOOK_EVERY_SECONDS)


def _look(folder: Path) -> list[tuple[Path, Stamp]]:
    """The exports in the folder, oldest first."""
    folder.mkdir(parents=True, exist_ok=True)
    found = []
    for path in folder.iterdir():
        if not _EXPORT.search(path.name) or path.is_symlink() or not path.is_file():
            continue
        with contextlib.suppress(OSError):  # moved away meanwhile
            stat = path.stat()
            found.append((path, (stat.st_size, stat.st_mtime_ns)))
    found.sort(key=lambda f: f[1][1])
    return found[:MAX_FILES]


def _delete(path: Path, at: Stamp) -> bool:
    try:
        stat = path.stat()
        if (stat.st_size, stat.st_mtime_ns) == at:  # otherwise a newer export took its place
            path.unlink()
    except FileNotFoundError:
        pass
    except OSError as error:
        logger.warning("chat export not deleted", extra={"error": type(error).__name__})
        return False
    return True
