"""Imports a WhatsApp chat export: a ``.txt``, or a ``.zip`` that also holds the files.

The same chat can be imported again and again; only new messages and files are added. Nothing is
sent anywhere: messages go to FORGE's database and files to the FORGE folder on the user's PC.
"""

import asyncio
import logging
import re
import uuid
import zipfile
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from itertools import pairwise
from pathlib import Path
from typing import IO, Literal
from zoneinfo import ZoneInfo

from sqlalchemy.ext.asyncio import AsyncSession

from forge_app.monitor.files import FileTooLargeError, ForgeFolder, runs_on_windows
from forge_app.settings import Settings
from forge_core.errors import InvalidError
from forge_core.monitor import alerts, chat, inbox, secrets, triage
from forge_core.monitor import service as monitor
from forge_core.monitor.models import WatchItem, WatchSource
from forge_core.monitor.service import NewFile, NewItem
from testforge.documents import extract

logger = logging.getLogger("forge.monitor")

MAX_UPLOAD_BYTES = 512 * 1024 * 1024
MAX_TEXT_BYTES = 30 * 1024 * 1024
MAX_ENTRIES = 12_000  # WhatsApp puts at most 10,000 messages in an export with files
MAX_EXPANDED_BYTES = 2 * 1024 * 1024 * 1024
KEEP = timedelta(days=31)  # how far back an import reads; the Today page shows no more
SHORT_ASK = 8  # words
BEFORE = timedelta(minutes=30)
ACT_ON = timedelta(days=7)  # older messages are kept but never land on the checklist

_BEFORE_IT = "\n\nMessage before it, from "
_WORDS_IN = frozenset(["txt", "md", "log", "csv", "json", "xml", "pdf", "docx", "xlsx", "xlsm"])
_TABLES = frozenset(["csv", "xlsx", "xlsm"])
_NAMED = re.compile(
    r"^WhatsApp Chat (?:with |- )(.+?)(?: ?\(\d+\))?\.(?:zip|txt)$|^(.+?)(?: ?\(\d+\))?\.zip$",
    re.IGNORECASE,
)
# Sent on their own these are chatter. A bug's screenshot comes with the words that need the user.
_MEDIA = {
    "jpg", "jpeg", "png", "gif", "webp", "heic", "mp4", "mov", "3gp", "mkv", "webm",
    "opus", "ogg", "m4a", "mp3", "aac", "amr", "wav", "vcf",
}  # fmt: skip


@dataclass(slots=True)
class Imported:
    source: WatchSource
    read: int  # messages FORGE had not read before
    asked: int  # of these, now on the checklist
    unsure: int  # of these, waiting under "Check these"
    known: int
    too_old: int
    files: int
    notes: list[str] = field(default_factory=list)


@dataclass(frozen=True, slots=True)
class WantedFile:
    """A file that belongs to a stored message and may still be on the user's phone."""

    source_id: uuid.UUID
    chat: str
    key: str  # of its message
    sent_at: datetime
    name: str
    path: str | None  # in WhatsApp's folder; without it the phone looks for the name


@dataclass(frozen=True, slots=True)
class Added:
    needed: int = 0  # messages that need the user
    files: list[WantedFile] = field(default_factory=list)


def chats_state(settings: Settings) -> Literal["ready", "needs_local_mode", "needs_folder"]:
    if not settings.local_mode:
        return "needs_local_mode"
    return "ready" if settings.files_dir else "needs_folder"


def folder(settings: Settings) -> ForgeFolder | None:
    return ForgeFolder(settings.files_dir) if settings.files_dir else None


def chat_name(given: str, filename: str) -> str:
    match = _NAMED.match(filename)
    name = " ".join(
        (given or ((match[1] or match[2]) if match else "")).replace("\x00", "").split()
    )
    if not name:
        raise InvalidError(
            "FORGE can't tell the name of the chat. Rename the file to WhatsApp Chat with NAME."
        )
    return name[:200]


class _Export:
    """The uploaded file: its messages, and its attachments when it is a ZIP."""

    def __init__(self, upload: IO[bytes], zone: ZoneInfo) -> None:
        self.zip: zipfile.ZipFile | None = None
        self.entries: dict[str, zipfile.ZipInfo] = {}
        if zipfile.is_zipfile(upload):
            upload.seek(0)
            self.zip = zipfile.ZipFile(upload)
            infos = [i for i in self.zip.infolist() if not i.is_dir()]
            expanded = sum(i.file_size for i in infos)
            if len(infos) > MAX_ENTRIES or expanded > MAX_EXPANDED_BYTES:
                raise InvalidError("This export is too big. Export the chat without media.")
            self.entries = {i.filename.rpartition("/")[2]: i for i in infos}
            text = self._chat_text()
        else:
            upload.seek(0)
            text = upload.read(MAX_TEXT_BYTES + 1)
        if len(text) > MAX_TEXT_BYTES:
            raise InvalidError("This chat is too long to read.")
        self.messages = chat.parse(text.decode("utf-8-sig", "replace"), zone, self.entries)

    def _chat_text(self) -> bytes:
        texts = [n for n in self.entries if n.lower().endswith(".txt")]
        # "_chat.txt" on iPhone, "WhatsApp Chat with ..." on Android. Others are attachments.
        texts.sort(key=lambda n: (n != "_chat.txt", not n.lower().startswith("whatsapp"), n))
        if not texts or self.zip is None:
            raise InvalidError("There is no chat in this ZIP. Use the file WhatsApp exported.")
        with self.zip.open(self.entries[texts[0]]) as source:
            return source.read(MAX_TEXT_BYTES + 1)

    def save(self, to: ForgeFolder, chat_folder: str, message: chat.Message) -> NewFile:
        if self.zip is None or message.file is None:  # pragma: no cover - checked by the caller
            raise KeyError
        info = self.entries[message.file]
        archive = self.zip
        with archive.open(info) as source:
            day = message.sent_at.date().isoformat()
            path, size = to.save(chat_folder, day, message.file, source)
        words = _words_in(message.file, info.file_size, lambda: archive.read(info))
        return NewFile(message.key, message.file, path, size, words)


def _words_in(name: str, size: int, read: Callable[[], bytes]) -> str:
    """The text of a document, so search finds it. Other files are found by name."""
    extension = name.rpartition(".")[2].lower()
    if extension not in _WORDS_IN or size > extract.MAX_BYTES:
        return ""
    try:
        text = extract.plain_text(name, read(), monitor.MAX_FILE_TEXT)[0]
    except extract.ExtractError:
        return ""
    if extension in _TABLES and secrets.mentions_password(text):
        return ""  # a column of passwords has no label next to each one
    return secrets.hide(text)


def _read(upload: IO[bytes], zone: ZoneInfo) -> _Export:
    try:
        return _Export(upload, zone)
    except chat.ChatFormatError as error:
        raise InvalidError(str(error)) from None
    except (zipfile.BadZipFile, NotImplementedError, RuntimeError, EOFError, OSError):
        raise InvalidError("This ZIP is damaged. Export the chat again.") from None


def _item(
    message: chat.Message,
    names: list[str],
    *,
    direct: bool,
    act: bool,
    before: chat.Message | None,
    habits: dict[tuple[str, str], bool],
) -> NewItem:
    text = message.text
    if not text and message.file:
        text = message.file
    first = " ".join(text.split("\n", 1)[0].split()) or "File (not in this export)"
    title = first if len(first) <= 200 else f"{first[:199]}…"
    verdict = (
        triage.triage(
            message.text,
            message.sent_at,
            names,
            mine=triage.is_me(message.author, names),
            direct=direct,
        )
        if act
        else triage.Verdict()
    )
    reason, unsure = verdict.reason, verdict.unsure
    if unsure and (always := habits.get((message.author, reason))) is not None:
        reason, unsure = (reason, False) if always else ("", False)
    body = text if text != title else ""
    if reason and before is not None and len(message.text.split()) <= SHORT_ASK:
        # "Keep this in the list" means little without the message it points at.
        what = before.text.removesuffix(chat.CUT_NOTE) or before.file or "a file"
        what = what if len(what) <= 500 else f"{what[:499]}…"
        body = f"{text}{_BEFORE_IT}{before.author}: {what}"
    return NewItem(
        external_id=message.key,
        kind="message",
        action="file" if message.file or message.omitted else "sent",
        title=title,
        body=body,
        author=message.author,
        topic=triage.topic(message.text),
        occurred_at=message.sent_at,
        reason=reason,
        unsure=unsure,
        due_at=verdict.due_at if reason else None,
    )


async def import_chat(
    db: AsyncSession,
    settings: Settings,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
    upload: IO[bytes],
    *,
    name: str,
    me: str,
    zone: ZoneInfo,
    file: str = "",
) -> Imported:
    """Read an export and keep only what needs the user.

    The export itself and the rest of the chat are not stored: FORGE remembers a fingerprint of
    each message, so the next export brings only what is new.
    """
    names = triage.split_names(me)
    if not names:
        raise InvalidError("Write your name as it appears in this chat.")
    export = await asyncio.to_thread(_read, upload, zone)
    now = datetime.now(UTC)
    people = sorted({m.author for m in export.messages})
    others = [p for p in people if not triage.is_me(p, names)]
    direct = len(people) <= 2 and any(p.casefold() == name.casefold() for p in people)
    if direct and len(others) == 2:
        raise InvalidError(
            f"Your name isn't in this chat. The names in it are {people[0]} and {people[1]}."
        )
    recent = [m for m in export.messages if m.sent_at > now - KEEP]

    source = await monitor.get_chat(db, workspace_id, user_id, name, ", ".join(names))
    in_alerts = await monitor.seen_in_alerts(db, workspace_id, source.id)
    recent = chat.as_in_alerts(recent, in_alerts)
    earlier = export.messages[: len(export.messages) - len(recent)]
    found = await _sort_out(db, source, recent, names, direct=direct, before=[*earlier, *recent])

    # Files first: the messages are stored even when some of them can't be saved.
    wanted = [m for m in found.kept if m.file in export.entries and m.key not in found.have_file]
    saved, notes = await asyncio.to_thread(_save_files, export, folder(settings), name, wanted)
    missing = sum(
        m.omitted or (m.file is not None and m.file not in export.entries)
        for m in found.kept
        if m.key in found.items
    )
    if missing:
        notes.append(
            f"{missing} files that belong to these were not in this export. "
            "Choose Include media to get them."
        )
    if len(others) == len(people) and people:
        notes.append("Your name is not among the people who wrote here, so check its spelling.")

    last = max((m.sent_at for m in export.messages), default=now)
    try:
        await monitor.record(
            db, workspace_id, source.id, list(found.items.values()), checked_until=min(last, now)
        )
        unused = await monitor.add_files(db, workspace_id, source.id, saved)
    except BaseException:
        await asyncio.to_thread(_delete, folder(settings), [f.path for f in saved])
        raise
    await asyncio.to_thread(_delete, folder(settings), unused)
    await _remember(db, source, found.fresh, now)
    await _complete(db, source, {m.key: m.text for m in recent}, now)
    source = await monitor.get_source(db, workspace_id, source.id)
    await db.refresh(source)
    done = Imported(
        source=source,
        read=len(found.fresh),
        asked=found.asked,
        unsure=found.unsure,
        known=len(recent) - len(found.fresh),
        too_old=len(export.messages) - len(recent),
        files=len(saved) - len(unused),
        notes=notes,
    )
    result = inbox.success(
        name,
        read=done.read,
        asked=done.asked,
        unsure=done.unsure,
        files=done.files,
        notes=notes,
    )
    await inbox.add_result(db, workspace_id, result, file=file)
    await alerts.filled(db, workspace_id, name)
    return done


def _documents_with(needed: list[chat.Message], messages: list[chat.Message]) -> list[chat.Message]:
    """Documents sent by the same person shortly before or after a message that needs the user."""
    times: dict[str, list[datetime]] = {}
    for m in needed:
        times.setdefault(m.author, []).append(m.sent_at)
    return [
        m
        for m in messages
        if m.file is not None
        and m.file.rpartition(".")[2].lower() not in _MEDIA
        and any(abs(m.sent_at - at) <= BEFORE for at in times.get(m.author, ()))
    ]


@dataclass(slots=True)
class _Found:
    fresh: list[chat.Message]  # not read before
    items: dict[str, NewItem]  # to store now, by the message's key
    kept: list[chat.Message]  # their messages, and those of items stored earlier
    have_file: set[str]
    asked: int
    unsure: int


async def _sort_out(
    db: AsyncSession,
    source: WatchSource,
    messages: list[chat.Message],
    names: list[str],
    *,
    direct: bool,
    before: list[chat.Message],
    old: frozenset[str] = frozenset(),
) -> _Found:
    """Which messages are new, and which of these need the user.

    ``old``: keys of messages that are here only to show what came before the new ones.
    """
    now = datetime.now(UTC)
    stored = await monitor.known_items(db, source.workspace_id, source.id)
    seen = await monitor.seen_messages(db, source.workspace_id, source.id) | stored.keys() | old
    habits = await monitor.habits(db, source.workspace_id, source.id)
    earlier = _before(before)
    # A long one may have been cut before what needs the user, so it is looked at again in full.
    fresh = [
        m
        for m in messages
        if m.key not in seen
        or (len(m.text) >= chat.CUT_AT and m.key not in stored and m.key not in old)
    ]
    items = {
        m.key: item
        for m in fresh
        if (
            item := _item(
                m,
                names,
                direct=direct,
                act=m.sent_at > now - ACT_ON,
                before=earlier.get(m.key),
                habits=habits,
            )
        ).reason
    }
    asked = sum(not item.unsure for item in items.values())
    unsure = len(items) - asked
    needed = [m for m in messages if m.key in items or m.key in stored]
    for m in _documents_with(needed, messages):
        if m.key not in stored and m.key not in items:
            items[m.key] = _item(m, names, direct=direct, act=False, before=None, habits=habits)
    kept = [m for m in messages if m.key in items or m.key in stored]
    have_file = {key for key, saved in stored.items() if saved}
    return _Found(fresh, items, kept, have_file, asked, unsure)


async def _remember(
    db: AsyncSession,
    source: WatchSource,
    fresh: list[chat.Message],
    now: datetime,
    *,
    approximate: bool = False,
) -> None:
    """Done last, so messages are read in full again when storing them broke off."""
    await monitor.mark_seen(
        db,
        source.workspace_id,
        source.id,
        {m.key: m.sent_at for m in fresh},
        forget_before=now - KEEP - timedelta(days=1),
        approximate=approximate,
    )


async def add_live(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
    *,
    name: str,
    me: str,
    group: bool,
    messages: list[chat.Live],
    approximate: bool = False,
) -> Added:
    """New messages of one chat from the user's phone, or from its alerts on their PC.

    ``approximate``: the times are when the alerts came.
    """
    now = datetime.now(UTC)
    recent = [m for m in messages if now - KEEP < m.sent_at < now + timedelta(days=1)]
    if not any(not m.old for m in recent):
        return Added()
    source, names = await _chat_of(db, workspace_id, user_id, name, me)
    read = chat.from_phone(recent)
    all_read = [m for m, _ in read]
    old = frozenset(m.key for m, is_old in read if is_old)
    found = await _sort_out(db, source, all_read, names, direct=not group, before=all_read, old=old)
    latest = min(max(m.sent_at for m in recent), now)
    until = max(latest, source.checked_until or latest)
    await monitor.record(
        db, workspace_id, source.id, list(found.items.values()), checked_until=until
    )
    await _remember(db, source, found.fresh, now, approximate=approximate)
    return Added(len(found.items), _missing_files(source, found, {}))


async def add_backup(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
    *,
    name: str,
    me: str,
    group: bool,
    copies: list[chat.Copy],
) -> Added:
    """What the phone's notifications missed or cut short, from WhatsApp's backup of one chat."""
    now = datetime.now(UTC)
    source, names = await _chat_of(db, workspace_id, user_id, name, me)
    until = now + timedelta(days=1)
    read = [r for r in chat.from_backup(copies) if now - KEEP < r.message.sent_at < until]
    messages = [r.message for r in read]
    stored = await monitor.stored_since(db, workspace_id, source.id, now - KEEP)
    twins = _twins(read, stored)
    found = await _sort_out(
        db,
        source,
        messages,
        names,
        direct=not group,
        before=messages,
        old=frozenset(twins),
    )
    await monitor.record(
        db,
        workspace_id,
        source.id,
        list(found.items.values()),
        checked_until=max((m.sent_at for m in messages), default=source.checked_until or now),
    )
    # The other copies count as read too, also on a night when the names can't be looked up.
    await _remember(db, source, [*found.fresh, *(m for m in messages if m.key in twins)], now)
    texts = {twins.get(m.key, m.key): m.text for m in messages}
    await _complete(db, source, texts, now)
    paths = {r.message.key: r.copy.path for r in read if r.copy.path}
    return Added(len(found.items), _missing_files(source, found, paths))


async def _chat_of(
    db: AsyncSession, workspace_id: uuid.UUID, user_id: uuid.UUID, name: str, me: str
) -> tuple[WatchSource, list[str]]:
    known = await monitor.find_chat(db, workspace_id, name)
    names = triage.split_names(known.me if known and known.me else me)
    source = await monitor.get_chat(db, workspace_id, user_id, name, ", ".join(names))
    return source, names


def _missing_files(
    source: WatchSource, found: _Found, paths: Mapping[str, str]
) -> list[WantedFile]:
    """Files of the messages that need the user. The phone may have them."""
    return [
        WantedFile(source.id, source.name, m.key, m.sent_at, m.file, paths.get(m.key))
        for m in found.kept
        if m.file and m.key not in found.have_file
    ]


def _twins(read: list[chat.FromBackup], stored: list[WatchItem]) -> dict[str, str]:
    """Messages stored under another key, because a mentioned name or an edit differs there."""
    by_minute: dict[datetime, list[WatchItem]] = {}
    for item in stored:
        minute = item.occurred_at.replace(second=0, microsecond=0)
        by_minute.setdefault(minute, []).append(item)
    known = {item.external_id for item in stored}
    twins: dict[str, str] = {}
    for r in read:
        if r.message.key in known or not (r.copy.edited or len(r.words) > 1):
            continue
        minute = r.message.sent_at.astimezone(UTC).replace(second=0, microsecond=0)
        for item in by_minute.get(minute, []):
            text, cut = _stored_text(item)
            if item.external_id in twins.values():
                continue
            if chat.same_words(r.words, text, cut=cut) or (
                r.copy.edited and item.author == r.message.author
            ):
                twins[r.message.key] = item.external_id
                break
    return twins


def _stored_text(item: WatchItem) -> tuple[str, bool]:
    """The message as it was stored, and if Android had cut it short."""
    text = (item.body or item.title).split(_BEFORE_IT, 1)[0]
    whole = text.removesuffix(chat.CUT_NOTE)
    return whole, whole != text


async def _complete(
    db: AsyncSession, source: WatchSource, texts: dict[str, str], now: datetime
) -> None:
    """Give stored messages that Android cut short their whole text."""
    stored = await monitor.stored_since(db, source.workspace_id, source.id, now - KEEP)
    bodies = {
        item.id: texts[item.external_id]
        for item in stored
        if item.external_id in texts and _stored_text(item)[1]
    }
    if bodies:
        await monitor.set_bodies(db, source.workspace_id, bodies)


async def keep_file(
    db: AsyncSession, settings: Settings, workspace_id: uuid.UUID, wanted: WantedFile, upload: Path
) -> None:
    """Put a file the phone sent into the FORGE folder, next to its message."""
    to = folder(settings)
    if to is None or runs_on_windows(wanted.name):
        return

    def save() -> NewFile:
        with upload.open("rb") as source:
            day = wanted.sent_at.date().isoformat()
            path, size = to.save(wanted.chat, day, wanted.name, source)
        words = _words_in(wanted.name, size, upload.read_bytes)
        return NewFile(wanted.key, wanted.name, path, size, words)

    saved = await asyncio.to_thread(save)
    try:
        unused = await monitor.add_files(db, workspace_id, wanted.source_id, [saved])
    except BaseException:
        await asyncio.to_thread(_delete, to, [saved.path])
        raise
    await asyncio.to_thread(_delete, to, unused)


def _before(messages: list[chat.Message]) -> dict[str, chat.Message]:
    """Each message's predecessor, when it was sent shortly before."""
    return {
        m.key: b for b, m in pairwise(messages) if timedelta(0) <= m.sent_at - b.sent_at <= BEFORE
    }


def _save_files(
    export: _Export, to: ForgeFolder | None, name: str, wanted: list[chat.Message]
) -> tuple[list[NewFile], list[str]]:
    if not wanted:
        return [], []
    if to is None:
        return [], [f"{len(wanted)} files were not saved because FORGE has no folder for them."]
    saved: list[NewFile] = []
    unsafe = failed = 0
    for message in wanted:
        file = message.file or ""
        if file.lower().endswith(".webp"):
            continue  # stickers
        if runs_on_windows(file):
            unsafe += 1
            continue
        try:
            saved.append(export.save(to, name, message))
        except (FileTooLargeError, zipfile.BadZipFile, RuntimeError, EOFError, OSError) as error:
            logger.warning("chat_file_not_saved", extra={"error": type(error).__name__})
            failed += 1
    notes = []
    if unsafe:
        notes.append(f"{unsafe} files were not saved because Windows could run them as programs.")
    if failed:
        notes.append(f"{failed} files could not be saved. Import the export again to retry.")
    return saved, notes


def _delete(to: ForgeFolder | None, paths: list[str]) -> None:
    if to is None:
        return
    for path in paths:
        try:
            to.delete(path)
        except OSError as error:
            logger.warning("chat_file_not_deleted", extra={"error": type(error).__name__})


async def remove_chat(
    db: AsyncSession, settings: Settings, workspace_id: uuid.UUID, source_id: uuid.UUID
) -> None:
    """Deletes a source with everything read from it, and the files FORGE saved for it."""
    paths = await monitor.file_paths(db, workspace_id, source_id)
    await monitor.remove_source(db, workspace_id, source_id)
    await asyncio.to_thread(_delete, folder(settings), paths)
