"""Reads the text file that WhatsApp's own "Export chat" makes. Plain rules, no I/O.

Android writes ``27/12/26, 5:34 pm - Asha: text`` and iPhone ``[27/12/26, 5:34:10 PM] Asha: text``.
Dates follow the phone's region and carry no time zone, so the caller passes the zone, and the
order of day and month is worked out from the whole file.

Tools that save a chat from WhatsApp Web write ``[12/27/26, 5:34:10 PM] Asha: <image omitted> hi``,
call the user "You" and repeat an album's caption for each of its files. Those are read too.

Passwords and one-time codes are hidden here, so nothing after this ever holds them.
"""

import hashlib
import re
from collections import Counter
from collections.abc import Collection
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta, tzinfo

from forge_core.monitor.secrets import ChatHider

_STAMP = (
    r"(\d{1,4})[./-](\d{1,2})[./-](\d{1,4}),?\s+"
    r"(\d{1,2})[:.](\d{2})(?:[:.](\d{2}))?\s*([AaPp])?\.?\s?(?:[Mm]\.?)?"
)
_ANDROID = re.compile(rf"^{_STAMP}\s+-\s+(.*)$")
_IPHONE = re.compile(rf"^\[{_STAMP}\]\s*(.*)$")
_INVISIBLE = re.compile("[\u200e\u200f\u202a-\u202e\u2066-\u2069\ufeff]")
_LRM = "\u200e"

_IPHONE_FILE = re.compile(r"<[^<>:]{1,40}:\s*([^<>]+\.\w{1,8})>")
_ANDROID_FILE = re.compile(r"^(.+\.\w{1,8}) \([^()]{1,40}\)$")
_OMITTED = re.compile(
    r"<Media omitted>|\b(?:image|video|audio|document|sticker|GIF|Contact card) omitted$", re.I
)
_OMITTED_FIRST = re.compile(
    r"^<(?:media|image|photo|video|audio|voice message|document|sticker|gif|contact(?: card)?)"
    r" omitted>\s*",
    re.I,
)
_FORWARDED = re.compile(r"^\[Forwarded\]\s*", re.I)
_PLACEHOLDER = re.compile(r"^<[\w ]{1,40} message>$", re.I)  # "<album message>"
_ALBUM = timedelta(seconds=5)
_EDITED = re.compile(r"\s*<This message was edited>$", re.I)
_DELETED = re.compile(r"^(?:This message was deleted|You deleted this message)\.?$", re.I)


class ChatFormatError(ValueError):
    """The file isn't a chat export FORGE can read; the message is safe to show."""


@dataclass(frozen=True, slots=True)
class Message:
    key: str  # the same for the same message in every export of the chat
    sent_at: datetime
    author: str
    text: str
    file: str | None  # name of the attached file inside the export
    omitted: bool  # a file was sent, but this export doesn't hold it


@dataclass(slots=True)
class _Raw:
    date: tuple[int, int, int]
    time: tuple[int, int, int]
    lines: list[str]


def _start(line: str) -> _Raw | None:
    clean = line.lstrip("\u200e\u200f\ufeff")
    match = _ANDROID.match(clean) or _IPHONE.match(clean)
    if match is None:
        return None
    a, b, c, hour, minute, second, half, rest = match.groups()
    h = int(hour)
    if half:
        h = h % 12 + (12 if half in "Pp" else 0)
    if h > 23 or int(minute) > 59 or int(second or 0) > 59:
        return None
    return _Raw((int(a), int(b), int(c)), (h, int(minute), int(second or 0)), [rest])


def _year(value: int) -> int:
    return value + 2000 if value < 100 else value


def _when(raw: _Raw, order: str) -> datetime | None:
    a, b, c = raw.date
    year, month, day = {"ymd": (a, b, c), "mdy": (c, a, b), "dmy": (c, b, a)}[order]
    try:
        return datetime(_year(year), month, day, *raw.time)
    except ValueError:
        return None


def _date_order(rows: list[_Raw]) -> str:
    """Day first, month first or year first: the one that gives valid dates in rising order."""
    if all(r.date[0] > 31 for r in rows):
        return "ymd"
    now = datetime.now(UTC).replace(tzinfo=None)

    def faults(order: str) -> int:
        count, last = 0, datetime.min
        for row in rows:
            when = _when(row, order)
            if when is None or (when - now).days > 1:
                count += 10
            elif when < last:
                count += 1
            else:
                last = when
        return count

    return min(("dmy", "mdy"), key=faults)  # day first when both fit


def _file(first_line: str, whole: str, names: Collection[str]) -> tuple[str, str] | None:
    """(file name, the message without the attachment note)."""
    for match in _IPHONE_FILE.finditer(whole):
        if match[1] in names or match[0].lower().startswith("<attached:"):
            return match[1], (whole[: match.start()] + whole[match.end() :]).strip()
    found = _ANDROID_FILE.match(first_line)
    if found and (found[1] in names or first_line.lower().endswith("(file attached)")):
        return found[1], whole.split("\n", 1)[1].strip() if "\n" in whole else ""
    return None


def parse(text: str, zone: tzinfo, names: Collection[str] = ()) -> list[Message]:
    """Every message a person sent, oldest first. WhatsApp's own notices are left out."""
    rows: list[_Raw] = []
    for line in text.replace("\u202f", " ").replace("\u00a0", " ").splitlines():
        started = _start(line)
        if started:
            rows.append(started)
        elif rows:
            rows[-1].lines.append(line)
    if not rows:
        raise ChatFormatError(
            "This isn't a chat that WhatsApp exported. In WhatsApp, open the chat, choose "
            "Export chat, and use the file it makes."
        )
    order = _date_order(rows)
    seen: Counter[tuple[str, str, str]] = Counter()
    hider = ChatHider()
    captions: dict[tuple[str, str], datetime] = {}
    messages: list[Message] = []
    for row in rows:
        local = _when(row, order)
        author, colon, body = row.lines[0].partition(": ")
        if author.startswith("- "):
            continue  # a notice in a chat saved from WhatsApp Web
        if not colon and row.lines[0].endswith(":"):
            author, colon = row.lines[0][:-1], ":"
        if local is None or not colon or len(author) > 100 or '"' in author:
            continue
        whole = "\n".join([body, *row.lines[1:]])
        clean = _EDITED.sub("", _INVISIBLE.sub("", whole).strip())
        clean = _FORWARDED.sub("", clean)
        if not clean or _DELETED.match(clean) or _PLACEHOLDER.match(clean):
            continue
        attached = _file(clean.split("\n", 1)[0], clean, names)
        tag = None
        if attached is None:
            tag = _OMITTED_FIRST.match(clean) or _OMITTED.search(clean)
        if attached:
            clean = attached[1]
        elif tag:
            clean = (clean[: tag.start()] + clean[tag.end() :]).strip()
        elif body.startswith(_LRM):
            continue  # iPhone marks its own notices this way
        sent_at = local.replace(tzinfo=zone)
        clean = hider.hide(clean, sent_at)
        # Exports with and without files must give a message the same key.
        author = _INVISIBLE.sub("", author).strip().lstrip("~").strip()
        parts = (local.isoformat(), author, f"[file]{clean}" if attached or tag else clean)
        seen[parts] += 1
        digest = hashlib.sha256("\x1f".join([*parts, str(seen[parts])]).encode()).hexdigest()
        if tag and clean:
            before = captions.get((author, clean))
            captions[author, clean] = sent_at
            if before is not None and timedelta(0) <= sent_at - before <= _ALBUM:
                continue  # the same caption on the next file of an album
        messages.append(
            Message(
                key=digest,
                sent_at=sent_at,
                author=author,
                text=clean,
                file=attached[0] if attached else None,
                omitted=tag is not None,
            )
        )
    return messages
