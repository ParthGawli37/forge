"""Opens WhatsApp's own encrypted backup (``msgstore.db.crypt15``) and reads the chosen chats.

The file is: one byte with the header's length, an optional marker byte, the header (protobuf, with
the 16-byte nonce in field 3.1), the database packed with zlib and sealed with AES-256-GCM, the
16-byte tag, and usually an MD5 of everything before it. The key is made from the 64-digit key that
WhatsApp shows when encrypted backups are turned on with a key instead of a password.
"""

import hashlib
import hmac
import re
import sqlite3
import zlib
from collections.abc import Collection, Iterator
from contextlib import closing
from dataclasses import dataclass, field
from datetime import datetime, tzinfo
from pathlib import Path
from typing import IO, Any

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

from forge_core.monitor.chat import Copy

MAX_OPENED_BYTES = 12 * 1024**3
_CHUNK = 1024 * 1024
_TAG = 16
_MARKER = 1

_FILES = frozenset([1, 2, 3, 9, 13, 20])  # photo, audio, video, document, GIF, sticker
_TEXT = 0
_MENTION = re.compile(r"@(\d{5,20})")


class BackupError(ValueError):
    """The message is for the user."""


def root_key(typed: str) -> bytes:
    """The key as WhatsApp shows it: 64 digits and letters a to f, often in groups of four."""
    digits = re.sub(r"[\s-]", "", typed)
    if not re.fullmatch(r"[0-9a-fA-F]{64}", digits):
        raise BackupError(
            "WHATSAPP_BACKUP_KEY is not a 64-digit key. Check it for missing characters."
        )
    return bytes.fromhex(digits)


def _file_key(root: bytes) -> bytes:
    inner = hmac.new(bytes(32), root, hashlib.sha256).digest()
    return hmac.new(inner, b"backup encryption\x01", hashlib.sha256).digest()


def _fields(data: bytes) -> dict[int, bytes]:
    """The length-delimited fields of a small protobuf message."""
    found: dict[int, bytes] = {}
    at = 0

    def number() -> int:
        nonlocal at
        value = shift = 0
        while True:
            byte = data[at]
            at += 1
            value |= (byte & 0x7F) << shift
            if byte < 0x80:
                return value
            shift += 7

    while at < len(data):
        tag = number()
        kind = tag & 7
        if kind == 0:
            number()
        elif kind == 1:
            at += 8
        elif kind == 2:
            length = number()
            found[tag >> 3] = data[at : at + length]
            at += length
        elif kind == 5:
            at += 4
        else:
            raise ValueError(kind)
    return found


def _nonce(backup: IO[bytes]) -> bytes:
    """Reads the header and leaves the file where the sealed part starts."""
    length = backup.read(1)
    if backup.read(1) != bytes([_MARKER]):
        backup.seek(1)
    header = backup.read(length[0] if length else 0)
    try:
        nonce = _fields(_fields(header)[3])[1]
    except (KeyError, IndexError, ValueError):
        nonce = b""
    if len(nonce) != 16:
        raise BackupError("This isn't an encrypted WhatsApp backup that FORGE can read.")
    return nonce


def decrypt(backup: Path, root: bytes, to: Path) -> None:
    """Write the opened database to ``to``. On any error nothing is left there."""
    try:
        with backup.open("rb") as source:
            nonce = _nonce(source)
            start = source.tell()
            with to.open("wb") as out:
                # The MD5 at the end is missing in some versions, so the tag has two places.
                if not _open(source, start, nonce, root, out, after_tag=16):
                    out.seek(0)
                    out.truncate()
                    if not _open(source, start, nonce, root, out, after_tag=0):
                        raise BackupError(
                            "The 64-digit key doesn't open this backup. Check "
                            "WHATSAPP_BACKUP_KEY, and that WhatsApp made a backup after you "
                            "turned the key on."
                        )
        with to.open("rb") as opened:
            if opened.read(16) != b"SQLite format 3\x00":
                raise BackupError("The backup opened, but there is no database in it.")
    except BaseException:
        to.unlink(missing_ok=True)
        raise


def _open(
    source: IO[bytes], start: int, nonce: bytes, root: bytes, out: IO[bytes], *, after_tag: int
) -> bool:
    end = source.seek(0, 2) - after_tag - _TAG
    if end <= start:
        return False
    source.seek(end)
    tag = source.read(_TAG)
    source.seek(start)
    if after_tag and not _checksum_fits(source, end + _TAG):
        return False
    source.seek(start)
    opener = Cipher(algorithms.AES(_file_key(root)), modes.GCM(nonce, tag)).decryptor()
    unpack = zlib.decompressobj()
    left = end - start
    written = 0
    broken = False
    while left:
        part = source.read(min(_CHUNK, left))
        left -= len(part)
        packed = opener.update(part)
        while packed and not broken and not unpack.eof:
            try:
                data = unpack.decompress(packed, 8 * _CHUNK)
            except zlib.error:
                broken = True  # the wrong key: the tag tells for sure
                break
            packed = unpack.unconsumed_tail
            written += len(data)
            if written > MAX_OPENED_BYTES:
                raise BackupError("This backup is too big for FORGE to open.")
            out.write(data)
    try:
        opener.finalize()
    except InvalidTag:
        return False
    if broken or not unpack.eof:
        raise BackupError("This backup is damaged. FORGE will try the next one.")
    return True


def _checksum_fits(source: IO[bytes], until: int) -> bool:
    digest = hashlib.md5(usedforsecurity=False)
    source.seek(0)
    left = until
    while left:
        part = source.read(min(_CHUNK, left))
        left -= len(part)
        digest.update(part)
    return source.read(16) == digest.digest()


@dataclass(slots=True)
class BackupChat:
    name: str
    group: bool
    messages: list[Copy] = field(default_factory=list)


def _connect(path: Path) -> sqlite3.Connection:
    db = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro&immutable=1", uri=True)
    db.row_factory = sqlite3.Row
    return db


def _columns(db: sqlite3.Connection, table: str) -> set[str]:
    return {row["name"] for row in db.execute(f"PRAGMA table_info({table})")}


def _contact_names(contacts: Path | None) -> dict[str, str]:
    """The names in the phone's address book, by WhatsApp id."""
    if contacts is None:
        return {}
    names: dict[str, str] = {}
    with closing(_connect(contacts)) as db:
        if {"jid", "display_name"} <= _columns(db, "wa_contacts"):
            own = "wa_name" if "wa_name" in _columns(db, "wa_contacts") else "NULL"
            for row in db.execute(f"SELECT jid, display_name, {own} AS own FROM wa_contacts"):  # noqa: S608 - a fixed column
                name = row["display_name"] or row["own"]
                if row["jid"] and name:
                    names[row["jid"]] = _one_line(name)
    return names


def _one_line(value: Any) -> str:
    return " ".join(str(value).replace("\x00", "").split())[:200]


class _People:
    """Who is who. WhatsApp hides numbers behind ids that end in ``@lid``; the map undoes that."""

    def __init__(self, db: sqlite3.Connection, names: dict[str, str], me: Collection[str]) -> None:
        self._names = names
        self._own = {d[-10:] for m in me if len(d := re.sub(r"\D", "", m)) >= 8}
        self._me = next((m for m in me if re.sub(r"[\d\s+()-]", "", m)), "")
        self._jids = {
            row["_id"]: (str(row["user"] or ""), str(row["raw_string"] or ""))
            for row in db.execute("SELECT _id, user, raw_string FROM jid")
        }
        self._real: dict[int, int] = {}
        if {"lid_row_id", "jid_row_id"} <= _columns(db, "jid_map"):
            self._real = {
                row["lid_row_id"]: row["jid_row_id"]
                for row in db.execute("SELECT lid_row_id, jid_row_id FROM jid_map")
            }
        self._by_user = {user: row_id for row_id, (user, _) in self._jids.items() if user}

    def name(self, row_id: int | None) -> str:
        ids = [i for i in (row_id, self._real.get(row_id or -1)) if i in self._jids]
        for i in reversed(ids):
            if name := self._names.get(self._jids[i][1]):
                return name
        for i in reversed(ids):
            user, jid = self._jids[i]
            if self._me and user[-10:] in self._own:
                return self._me
            if jid.endswith("@s.whatsapp.net"):
                return f"+{user}"
        return "Someone"

    def mentioned(self, digits: str) -> str:
        """The name for ``@digits`` in a text, or the digits when nobody is known by them."""
        row_id = self._by_user.get(digits)
        name = self.name(row_id) if row_id is not None else ""
        return digits if name in ("", "Someone") else name


def read(
    database: Path,
    contacts: Path | None,
    chosen: Collection[str],
    *,
    me: Collection[str],
    since: datetime,
    zone: tzinfo,
) -> list[BackupChat]:
    """The messages of the chosen chats since a time, oldest first. Other chats are not read."""
    wanted = {_one_line(name) for name in chosen}
    try:
        with closing(_connect(database)) as db:
            missing = {"_id", "chat_row_id", "from_me", "timestamp", "text_data", "message_type"}
            missing -= _columns(db, "message")
            if missing:
                raise BackupError(
                    "WhatsApp changed how it stores messages, so FORGE can't read this backup."
                )
            people = _People(db, _contact_names(contacts), me)
            found: dict[str, BackupChat] = {}
            for row in db.execute("SELECT _id, jid_row_id, subject FROM chat").fetchall():
                group = bool(row["subject"])
                name = _one_line(row["subject"] or people.name(row["jid_row_id"]))
                if name not in wanted:
                    continue
                chat = found.setdefault(name, BackupChat(name, group))
                chat.messages += _messages(
                    db, people, row["_id"], "" if group else name, since, zone
                )
            for chat in found.values():
                chat.messages.sort(key=lambda m: m.sent_at)
            return list(found.values())
    except sqlite3.DatabaseError:
        raise BackupError(
            "FORGE couldn't read the database in this backup. It will try the next one."
        ) from None


def _messages(
    db: sqlite3.Connection,
    people: _People,
    chat_id: int,
    partner: str,
    since: datetime,
    zone: tzinfo,
) -> Iterator[Copy]:
    media = _columns(db, "message_media")
    if "message_row_id" in media:
        columns = [
            f"media.{c}" if c in media else f"NULL AS {c}"
            for c in ("file_path", "media_name", "media_caption")
        ]
        join = "LEFT JOIN message_media media ON media.message_row_id = m._id"
    else:
        columns, join = ["NULL AS file_path, NULL AS media_name, NULL AS media_caption"], ""
    edited = "0"
    if "message_row_id" in _columns(db, "message_edit_info"):
        edited = "m._id IN (SELECT message_row_id FROM message_edit_info)"
    sender = "sender_jid_row_id" if "sender_jid_row_id" in _columns(db, "message") else "NULL"
    # Only fixed names go into this text; values are bound.
    sql = f"""
        SELECT m._id, m.from_me, m.timestamp, m.text_data, m.message_type, {sender} AS sender,
               {edited} AS edited, {", ".join(columns)}
        FROM message m {join}
        WHERE m.chat_row_id = ? AND m.timestamp >= ?
        ORDER BY m.timestamp, m._id
    """  # noqa: S608
    # From the start of a minute, because equal messages are counted per minute.
    start = int(since.replace(second=0, microsecond=0).timestamp() * 1000)
    done: set[int] = set()
    for row in db.execute(sql, (chat_id, start)):
        file = row["message_type"] in _FILES
        if row["_id"] in done or (row["message_type"] != _TEXT and not file):
            continue
        done.add(row["_id"])
        text = str(row["media_caption"] or row["text_data"] or "")
        path = str(row["file_path"] or "")
        name = str(row["media_name"] or path.rpartition("/")[2])
        if row["message_type"] == 9 and text == name:
            text = ""
        if not text and not file:
            continue
        # The names are marked, so that they can be told from the words around them.
        text = _MENTION.sub(
            lambda m: f"@\x00{people.mentioned(m[1])}\x00", text.replace("\x00", "")
        )
        yield Copy(
            author="You" if row["from_me"] else partner or people.name(row["sender"]),
            text=text,
            sent_at=datetime.fromtimestamp(row["timestamp"] / 1000, zone),
            file=_one_line(name) if file else None,
            path=path or None,
            edited=bool(row["edited"]),
        )
