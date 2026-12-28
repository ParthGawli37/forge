"""Opening WhatsApp's encrypted backup."""

import base64
import sqlite3
from pathlib import Path

import pytest

from forge_core.monitor.backup import BackupError, decrypt, read, root_key
from forge_core.monitor.chat import same_words
from tests.integration.backups import KEY, seal

# Made by another program (wa-crypt-tools) from a database with one made-up row, to be sure that
# FORGE reads WhatsApp's format and not only its own idea of it.
OTHER = (
    "hQEIARoSChBGCWJk5/bKSaZYuF3XVvRdIm0KCjIuMjMuMTguMTIaAjAwIAAoATABOAFAAUgBUAFYAWABaAFwAXgB"
    "gAEBiAEBkAEBmAEBoAEBqAEBsAEBuAEBwAEByAEB0AEB2AEB4AEB6AEB8AEB+AEBgAIBiAIBkAIAmAIBoAIBqAIB"
    "uAIBKVdNGdsop3NaOEVHkfdnAPbZ2EwbgOMZWw6zoiM4So+usm407Pfy3B8gEukfkFHZzR8wKXS6Ikk4zCGHtRSR"
    "PmOC5RwBwMKQgsacs42s7Z5Os98h6kZPzhiXUhQlHXC61FsU+nW/NyIniR37K4/wg73xp5Jg9NEDwPylc2bnZlYB"
    "QopY7eSzLOWgt57TiVSJV+hT6kbdU0GCnwEtdw6ZKg=="
)


def database(path: Path) -> bytes:
    db = sqlite3.connect(path)
    db.execute("CREATE TABLE t (a)")
    db.execute("INSERT INTO t VALUES ('made up')")
    db.commit()
    return path.read_bytes()


def opened(tmp_path: Path, backup: bytes, key: str = KEY) -> str:
    source, to = tmp_path / "backup", tmp_path / "opened"
    source.write_bytes(backup)
    decrypt(source, root_key(key), to)
    return str(sqlite3.connect(to).execute("SELECT a FROM t").fetchone()[0])


def test_opens_a_backup_made_by_another_program(tmp_path: Path) -> None:
    assert opened(tmp_path, base64.b64decode(OTHER)) == "made up"


@pytest.mark.parametrize("checksum", [True, False])
@pytest.mark.parametrize("marker", [True, False])
def test_opens_every_variant(tmp_path: Path, checksum: bool, marker: bool) -> None:
    backup = seal(database(tmp_path / "db"), checksum=checksum, marker=marker)
    typed = " ".join(KEY[i : i + 4] for i in range(0, 64, 4)).upper()
    assert opened(tmp_path, backup, typed) == "made up"


def test_leaves_nothing_behind_when_it_cannot_open(tmp_path: Path) -> None:
    good = seal(database(tmp_path / "db"))
    changed = good[:100] + bytes([good[100] ^ 1]) + good[101:]
    for backup, key, says in (
        (good, "f" * 64, "doesn't open this backup"),
        (changed, KEY, "doesn't open this backup"),
        (good[:60], KEY, "doesn't open this backup"),
        (b"", KEY, "isn't an encrypted WhatsApp backup"),
        (b"PK" + bytes(500), KEY, "isn't an encrypted WhatsApp backup"),
        (seal(b"no database"), KEY, "no database in it"),
    ):
        with pytest.raises(BackupError, match=says):
            opened(tmp_path, backup, key)
        assert not (tmp_path / "opened").exists()


def test_says_when_the_key_or_the_database_is_wrong(tmp_path: Path) -> None:
    from datetime import UTC, datetime

    with pytest.raises(BackupError, match="not a 64-digit key"):
        root_key("my password")
    database(tmp_path / "db")
    now = datetime.now(UTC)
    with pytest.raises(BackupError, match="changed how it stores"):
        read(tmp_path / "db", None, ["QA Group"], me=[], since=now, zone=UTC)


@pytest.mark.parametrize(
    ("words", "stored", "cut", "same"),
    [
        (("plain",), "plain", False, True),
        (("plain text",), "plain", False, False),
        (("plain text",), "plain", True, True),
        (("Hi @", " check"), "Hi @Parth Gavli check", False, True),
        (("Hi @", " check"), "Hi @Parth Gavli look", False, False),
        (("Hi @", " check"), "Hi @ check", False, False),
        (("@", ""), "@Parth", False, True),
        (("@", ""), "@" + "x" * 61, False, False),
        (("@", " and @", " go"), "@Asha and @Ravi go", False, True),
        (("@", " and @", " go"), "@Asha or @Ravi go", False, False),
        (("@", " and @", " go there"), "@Asha and @Ravi go", True, True),
        (("@", " and @", " go there"), "@Asha a", True, True),
        (("@", " and @", " go there"), "@As", True, True),
        (("Hello @", " go"), "Hell", True, True),
        (("Hello @", " go"), "Bye", True, False),
    ],
)
def test_same_words(words: tuple[str, ...], stored: str, cut: bool, same: bool) -> None:
    assert same_words(words, stored, cut=cut) is same
