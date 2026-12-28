"""Makes a WhatsApp backup like the phone's own, with made-up chats."""

import hashlib
import os
import sqlite3
import zlib
from collections.abc import Iterable
from datetime import datetime
from pathlib import Path
from typing import Any

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from forge_core.monitor.backup import _file_key

KEY = "0123456789abcdef" * 4


def seal(database: bytes, key: str = KEY, *, checksum: bool = True, marker: bool = True) -> bytes:
    nonce = os.urandom(16)
    iv = b"\x0a\x10" + nonce
    header = b"\x08\x01\x1a" + bytes([len(iv)]) + iv + b"\x22\x04\x0a\x0200"
    head = bytes([len(header)]) + (b"\x01" if marker else b"") + header
    sealed = AESGCM(_file_key(bytes.fromhex(key))).encrypt(nonce, zlib.compress(database), None)
    whole = head + sealed
    return whole + hashlib.md5(whole, usedforsecurity=False).digest() if checksum else whole


class Msgstore:
    """The tables FORGE reads, with the columns it needs."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.db = sqlite3.connect(path)
        self.db.executescript(
            """
            CREATE TABLE jid (_id INTEGER PRIMARY KEY, user TEXT, raw_string TEXT);
            CREATE TABLE jid_map (lid_row_id INTEGER PRIMARY KEY, jid_row_id INTEGER);
            CREATE TABLE chat (_id INTEGER PRIMARY KEY, jid_row_id INTEGER, subject TEXT);
            CREATE TABLE message (_id INTEGER PRIMARY KEY, chat_row_id INTEGER, from_me INTEGER,
                sender_jid_row_id INTEGER, timestamp INTEGER, message_type INTEGER, text_data TEXT);
            CREATE TABLE message_media (message_row_id INTEGER PRIMARY KEY, file_path TEXT,
                media_name TEXT, media_caption TEXT);
            CREATE TABLE message_edit_info (message_row_id INTEGER PRIMARY KEY);
            """
        )

    def _add(self, table: str, **values: Any) -> int:
        names, marks = ", ".join(values), ", ".join("?" * len(values))
        sql = f"INSERT INTO {table} ({names}) VALUES ({marks})"  # noqa: S608 - fixed names
        return self.db.execute(sql, tuple(values.values())).lastrowid or 0

    def person(self, number: str, lid: str = "") -> int:
        jid = self._add("jid", user=number, raw_string=f"{number}@s.whatsapp.net")
        if not lid:
            return jid
        hidden = self._add("jid", user=lid, raw_string=f"{lid}@lid")
        self._add("jid_map", lid_row_id=hidden, jid_row_id=jid)
        return hidden

    def group(self, subject: str) -> int:
        jid = self._add("jid", user=subject, raw_string="1@g.us")
        return self._add("chat", jid_row_id=jid, subject=subject)

    def personal(self, person: int) -> int:
        return self._add("chat", jid_row_id=person, subject=None)

    def message(
        self,
        chat: int,
        sender: int | None,
        at: datetime,
        text: str | None,
        *,
        kind: int = 0,
        path: str | None = None,
        name: str | None = None,
        edited: bool = False,
    ) -> None:
        row = self._add(
            "message",
            chat_row_id=chat,
            from_me=int(sender is None),
            sender_jid_row_id=sender or 0,
            timestamp=int(at.timestamp() * 1000),
            message_type=kind,
            text_data=text,
        )
        if path or name:
            self._add("message_media", message_row_id=row, file_path=path, media_name=name)
        if edited:
            self._add("message_edit_info", message_row_id=row)

    def bytes(self) -> bytes:
        self.db.commit()
        return self.path.read_bytes()


def contacts(path: Path, names: Iterable[tuple[str, str]]) -> bytes:
    db = sqlite3.connect(path)
    db.execute("CREATE TABLE wa_contacts (jid TEXT, display_name TEXT, wa_name TEXT)")
    rows = [(f"{number}@s.whatsapp.net", name, None) for number, name in names]
    db.executemany("INSERT INTO wa_contacts VALUES (?, ?, ?)", rows)
    db.commit()
    return path.read_bytes()
