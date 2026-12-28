"""Files from the owner's phone: WhatsApp's nightly backup, and documents that belong to messages.

They come in parts and wait in a temporary folder. The backup is opened there with the owner's
64-digit key (WHATSAPP_BACKUP_KEY), only the chats ticked on the phone are read, and then both the
backup and the opened database are deleted.
"""

import asyncio
import contextlib
import logging
import shutil
import tempfile
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal
from zoneinfo import ZoneInfo

from sqlalchemy.ext.asyncio import AsyncSession

from forge_app.monitor import chats
from forge_app.monitor.chats import WantedFile
from forge_app.monitor.files import MAX_FILE_BYTES, FileTooLargeError
from forge_app.platform.db import set_workspace
from forge_app.settings import Settings
from forge_core.errors import DomainError
from forge_core.monitor import backup, triage
from forge_core.monitor import service as monitor
from forge_core.monitor.backup import BackupError
from forge_core.monitor.models import Phone

logger = logging.getLogger(__name__)

Kind = Literal["contacts", "backup", "file"]
MAX_BYTES: dict[str, int] = {
    "contacts": 200 * 1024 * 1024,
    "backup": 6 * 1024**3,
    "file": MAX_FILE_BYTES,
}
MAX_WANTED = 200
ASK_AT_ONCE = 5


@dataclass(slots=True)
class _Upload:
    stamp: str
    size: int
    path: Path
    have: int = 0


class PhoneUploads:
    def __init__(self, app_state: Any) -> None:
        self._state = app_state
        self._folder: Path | None = None
        self._open: dict[tuple[uuid.UUID, str], _Upload] = {}
        self._contacts: dict[uuid.UUID, Path] = {}
        self._wanted: dict[uuid.UUID, dict[str, WantedFile]] = {}
        self._tasks: set[asyncio.Task[None]] = set()
        self._one_backup = asyncio.Lock()

    def want(self, phone_id: uuid.UUID, files: Sequence[WantedFile]) -> None:
        wanted = self._wanted.setdefault(phone_id, {})
        for file in files:
            if len(wanted) < MAX_WANTED or file.key in wanted:
                wanted[file.key] = file

    def wanted(self, phone_id: uuid.UUID) -> list[dict[str, str | None]]:
        """What the phone should look for next."""
        files = list(self._wanted.get(phone_id, {}).values())[:ASK_AT_ONCE]
        return [{"key": f.key, "name": f.name, "path": f.path} for f in files]

    def is_wanted(self, phone_id: uuid.UUID, key: str) -> bool:
        return key in self._wanted.get(phone_id, {})

    def not_there(self, phone_id: uuid.UUID, key: str) -> None:
        self._wanted.get(phone_id, {}).pop(key, None)

    async def add(
        self, phone_id: uuid.UUID, kind: Kind, stamp: str, size: int, offset: int, data: bytes
    ) -> tuple[int, Path | None]:
        """Store a part. Returns how much is here, and the file once it is complete."""
        at = (phone_id, kind)
        upload = self._open.get(at)
        if upload is None or (upload.stamp, upload.size) != (stamp, size):
            if upload is not None:
                await asyncio.to_thread(upload.path.unlink, missing_ok=True)
            path = await asyncio.to_thread(self._new_path)
            upload = self._open[at] = _Upload(stamp, size, path)
        if offset != upload.have or offset + len(data) > size:
            return upload.have, None  # the phone goes on from here

        def write() -> None:
            with upload.path.open("ab") as out:
                out.truncate(upload.have)  # in case an earlier write broke off
                out.write(data)

        await asyncio.to_thread(write)
        upload.have += len(data)
        if upload.have < size:
            return upload.have, None
        del self._open[at]
        return upload.have, upload.path

    def _new_path(self) -> Path:
        if self._folder is None:
            self._folder = Path(tempfile.mkdtemp(prefix="forge-phone-"))
        path = self._folder / uuid.uuid4().hex
        path.touch()
        return path

    async def finish_file(
        self, workspace_id: uuid.UUID, phone_id: uuid.UUID, key: str, path: Path
    ) -> None:
        wanted = self._wanted.get(phone_id, {}).pop(key, None)
        try:
            if wanted is None:
                return
            async with self._state.sessionmaker() as db:
                await set_workspace(db, str(workspace_id))
                await chats.keep_file(db, self._state.settings, workspace_id, wanted, path)
        except (OSError, FileTooLargeError) as error:
            logger.warning("phone_file_not_saved", extra={"error": type(error).__name__})
        finally:
            await asyncio.to_thread(path.unlink, missing_ok=True)

    async def finish_contacts(self, phone_id: uuid.UUID, path: Path) -> None:
        if (old := self._contacts.pop(phone_id, None)) is not None:
            await asyncio.to_thread(old.unlink, missing_ok=True)
        self._contacts[phone_id] = path

    def finish_backup(
        self,
        workspace_id: uuid.UUID,
        phone_id: uuid.UUID,
        path: Path,
        *,
        chosen: list[str],
        zone: ZoneInfo,
    ) -> None:
        """Read it in the background: opening a big one takes a while."""
        contacts = self._contacts.pop(phone_id, None)
        task = asyncio.create_task(
            self._read_backup(workspace_id, phone_id, path, contacts, chosen, zone)
        )
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def wait(self) -> None:
        """Until every backup that arrived is read."""
        while self._tasks:
            await asyncio.gather(*self._tasks, return_exceptions=True)

    async def stop(self) -> None:
        for task in list(self._tasks):
            task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await self.wait()
        if self._folder is not None:
            await asyncio.to_thread(shutil.rmtree, self._folder, ignore_errors=True)
            self._folder = None

    async def _read_backup(
        self,
        workspace_id: uuid.UUID,
        phone_id: uuid.UUID,
        path: Path,
        contacts: Path | None,
        chosen: list[str],
        zone: ZoneInfo,
    ) -> None:
        opened = [path.with_suffix(".chats"), path.with_suffix(".names")]
        try:
            async with self._one_backup, self._state.sessionmaker() as db:
                await set_workspace(db, str(workspace_id))
                phone = await monitor.get_phone(db, workspace_id, phone_id)
                if phone is None:
                    return
                try:
                    note = await self._add_chats(db, phone, path, contacts, opened, chosen, zone)
                except (BackupError, DomainError) as error:
                    note = str(error)
                except Exception as error:
                    # Only the kind of error: its text could hold words from a chat.
                    logger.error("backup_not_read", extra={"error": type(error).__name__})
                    await db.rollback()
                    await set_workspace(db, str(workspace_id))
                    note = "FORGE couldn't read the backup. It will try the next one."
                await monitor.backup_read(db, workspace_id, phone_id, note)
            self._state.clickup.wake()
        finally:
            for file in [path, contacts, *opened]:
                if file is not None:
                    file.unlink(missing_ok=True)

    async def _add_chats(
        self,
        db: AsyncSession,
        phone: Phone,
        path: Path,
        contacts: Path | None,
        opened: list[Path],
        chosen: list[str],
        zone: ZoneInfo,
    ) -> str:
        root = key_of(self._state.settings)
        if root is None:
            raise BackupError("Put your 64-digit key into WHATSAPP_BACKUP_KEY first.")
        database, names = opened
        workspace_id, phone_id = phone.workspace_id, phone.id
        user_id, me = phone.created_by, phone.me  # a commit expires the row

        def read() -> tuple[list[backup.BackupChat], bool]:
            backup.decrypt(path, root, database)
            have_names = contacts is not None
            if contacts is not None:
                try:
                    backup.decrypt(contacts, root, names)
                except BackupError:
                    have_names = False
            found = backup.read(
                database,
                names if have_names else None,
                chosen,
                me=triage.split_names(me),
                since=datetime.now(UTC) - chats.KEEP,
                zone=zone,
            )
            return found, have_names

        found, have_names = await asyncio.to_thread(read)
        for part in found:
            added = await chats.add_backup(
                db,
                workspace_id,
                user_id,
                name=part.name,
                me=me,
                group=part.group,
                copies=part.messages,
            )
            self.want(phone_id, added.files)
        missing = [name for name in chosen if name not in {part.name for part in found}]
        notes = []
        if missing:
            notes.append(f"Not found in the backup: {', '.join(missing)}.")
        if not have_names:
            notes.append("The backup of your contacts' names could not be read.")
        return " ".join(notes)


def key_of(settings: Settings) -> bytes | None:
    typed = settings.whatsapp_backup_key.get_secret_value() if settings.whatsapp_backup_key else ""
    return backup.root_key(typed) if typed.strip() else None


def has_backup_key(settings: Settings) -> bool:
    key = settings.whatsapp_backup_key
    return key is not None and bool(key.get_secret_value().strip())
