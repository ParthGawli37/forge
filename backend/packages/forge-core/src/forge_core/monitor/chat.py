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
from collections.abc import Collection, Iterable
from dataclasses import dataclass, replace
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
# Notifications show files as "\U0001f4f7 Photo", "\U0001f4f7 the caption" or
# "\U0001f4c4 plan.pdf (2 pages)".
_LIVE_DOCUMENT = re.compile(
    r"^(?:\U0001f4c4|\U0001f4c3|\U0001f4ce)\s*(.+?\.\w{1,8})(?:\s*\([^()]*\))?$"
)
_LIVE_FILE = re.compile(
    r"^(?:\U0001f4f7|\U0001f4f8|\U0001f5bc|\U0001f3a5|\U0001f4f9|\U0001f3a4|\U0001f3b5|\U0001f3a7|\U0001f4c4"
    r"|\U0001f4ce|\U0001f47e|\U0001f49f)\ufe0f?\s*"
)
_LIVE_LABEL = re.compile(
    r"(?:photo|video|audio|voice message|document|gif|sticker)?(?:\s*\(?\d+:\d{2}(?::\d{2})?\)?)?",
    re.I,
)
# Android cuts the text of a notification at 1,024 characters.
CUT_AT = 1024
CUT_NOTE = "\n[Cut short by Android. The rest is in WhatsApp.]"
_SAME = 900
_LONGEST_NAME = 60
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


def _identity(local: datetime, text: str, *, file: bool) -> tuple[str, str]:
    """What every copy of a message agrees on: the minute, and the text Android passes on.

    The sender is left out, because exports, notifications and backups can name them differently.
    """
    minute = local.replace(second=0, microsecond=0, tzinfo=None).isoformat()
    return minute, f"[file]{text}"[:_SAME] if file else text[:_SAME]


def _key(parts: tuple[str, str], nth: int) -> str:
    return hashlib.sha256("\x1f".join([*parts, str(nth)]).encode()).hexdigest()


@dataclass(frozen=True, slots=True)
class Live:
    """A message as a phone's notification showed it."""

    author: str
    text: str
    sent_at: datetime  # in the phone's time zone
    nth: int = 1  # the phone counts equal messages sent in the same minute
    old: bool = False  # delivered before, and sent again to show what came before the new ones


def from_phone(messages: Iterable[Live]) -> list[tuple[Message, bool]]:
    """The messages a later export of the chat will hold, with the same keys, and if each is old."""
    hider = ChatHider()
    used: dict[str, Live] = {}
    found: list[tuple[Message, bool]] = []
    for live in sorted(messages, key=lambda m: m.sent_at):
        text = _INVISIBLE.sub("", live.text).strip()
        author = _INVISIBLE.sub("", live.author).strip().lstrip("~").strip()
        if not text or not author or _DELETED.match(text):
            continue
        name = None
        file = False
        if match := _LIVE_DOCUMENT.match(text):
            file, name, text = True, match[1], ""
        elif match := _LIVE_FILE.match(text):
            file = True
            rest = text[match.end() :].strip()
            text = "" if _LIVE_LABEL.fullmatch(rest) else rest
        text = hider.hide(text, live.sent_at)
        parts = _identity(live.sent_at, text, file=file)
        nth = live.nth
        while (key := _key(parts, nth)) in used and used[key] != live:
            nth += 1  # a photo and a video, say, which look the same here
        if key in used:
            continue
        used[key] = live
        if len(live.text) >= CUT_AT:
            text += CUT_NOTE
        message = Message(key, live.sent_at, author, text, name, omitted=file and name is None)
        found.append((message, live.old))
    return found


@dataclass(frozen=True, slots=True)
class AlertTitle:
    chat: str
    group: bool
    author: str


_ALERT_COUNT = re.compile(r"\s*\(\d+ (?:new )?messages?\)$", re.I)
_NOT_A_CHAT = frozenset(["whatsapp", "whatsapp business", "whatsapp web"])
_SUMMARY = re.compile(
    r"^\d+ (?:new )?messages?(?: from \d+ chats?)?$|^checking for new messages", re.I
)


def alert_title(title: str) -> AlertTitle | None:
    """Whose message an alert shows: "Asha", or "QA Group (2 messages): Asha" in a group."""
    clean = " ".join(_INVISIBLE.sub("", title).replace("\x00", "").split())
    group, colon, author = clean.rpartition(": ")
    name = _ALERT_COUNT.sub("", group if colon else clean).strip()[:200]
    if not name or name.casefold() in _NOT_A_CHAT:
        return None
    return AlertTitle(name, bool(colon), (author.strip()[:200] if colon else "") or name)


def is_summary(text: str) -> bool:
    """WhatsApp's own count of messages, not a message."""
    return _SUMMARY.match(text.strip()) is not None


# An alert comes at most this many minutes after its message, unless the phone was away for long.
_ALERT_AFTER = 10


def as_in_alerts(messages: list[Message], in_alerts: Collection[str]) -> list[Message]:
    """Give messages that an alert already brought the key they got then.

    An alert only has the time it came, so its key can be from a later minute.
    """
    left = set(in_alerts) - {m.key for m in messages}
    if not left:
        return messages
    found = []
    for m in messages:
        if m.key not in in_alerts:
            for minutes in (*range(1, _ALERT_AFTER + 1), -1):
                at = m.sent_at + timedelta(minutes=minutes)
                has_file = m.file is not None or m.omitted
                key = _key(_identity(at, m.text, file=has_file), 1)
                if key in left:
                    left.discard(key)
                    m = replace(m, key=key)
                    break
        found.append(m)
    return found


@dataclass(frozen=True, slots=True)
class Copy:
    """A message as WhatsApp's own backup holds it.

    A mentioned person's name stands between two NUL characters, because the backup only has a
    number there and other copies can show another name.
    """

    author: str
    text: str
    sent_at: datetime
    file: str | None = None  # its name; empty when unknown
    path: str | None = None  # where the file is in WhatsApp's folder on the phone
    edited: bool = False


@dataclass(frozen=True, slots=True)
class FromBackup:
    message: Message
    words: tuple[str, ...]  # the text without the names of mentioned people
    copy: Copy


def from_backup(copies: Iterable[Copy]) -> list[FromBackup]:
    """The messages with the same keys that exports and notifications give them."""
    hider = ChatHider()
    seen: Counter[tuple[str, str]] = Counter()
    found = []
    for copy in copies:
        marked = _INVISIBLE.sub("", copy.text).strip()
        if not marked and copy.file is None:
            continue
        marked = hider.hide(marked, copy.sent_at)
        text = marked.replace("\x00", "")
        parts = _identity(copy.sent_at, text, file=copy.file is not None)
        seen[parts] += 1
        message = Message(
            key=_key(parts, seen[parts]),
            sent_at=copy.sent_at,
            author=copy.author,
            text=text,
            file=copy.file or None,
            omitted=copy.file == "",
        )
        found.append(FromBackup(message, tuple(marked.split("\x00")[::2]), copy))
    return found


def same_words(words: tuple[str, ...], stored: str, *, cut: bool) -> bool:
    """Whether a stored text is this message with other names for the mentioned people.

    ``cut``: Android cut the stored text, so it ends early.
    """
    if len(words) == 1 or len(stored) <= len(words[0]):
        return words[0].startswith(stored) if cut else words == (stored,)
    if not stored.startswith(words[0]):
        return False
    rest = stored[len(words[0]) :]
    for part in words[1:-1]:
        start = rest.find(part, 1, _LONGEST_NAME + len(part))
        if start < 0:
            return cut and _ends_in(part, rest)
        rest = rest[start + len(part) :]
    if cut:
        return rest.find(words[-1], 1) > 0 or _ends_in(words[-1], rest)
    return rest.endswith(words[-1]) and 0 < len(rest) - len(words[-1]) <= _LONGEST_NAME


def _ends_in(part: str, rest: str) -> bool:
    """Whether ``rest`` is a name and then the beginning of ``part``."""
    return any(part.startswith(rest[i:]) for i in range(1, min(len(rest), _LONGEST_NAME) + 1))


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
    seen: Counter[tuple[str, str]] = Counter()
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
        parts = _identity(local, clean, file=bool(attached or tag))
        seen[parts] += 1
        if tag and clean:
            before = captions.get((author, clean))
            captions[author, clean] = sent_at
            if before is not None and timedelta(0) <= sent_at - before <= _ALBUM:
                continue  # the same caption on the next file of an album
        messages.append(
            Message(
                key=_key(parts, seen[parts]),
                sent_at=sent_at,
                author=author,
                text=clean,
                file=attached[0] if attached else None,
                omitted=tag is not None,
            )
        )
    return messages
