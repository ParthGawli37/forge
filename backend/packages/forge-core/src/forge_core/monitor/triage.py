"""Decides whether a chat message needs the user. Fixed rules for English and Hinglish, no AI.

Clear asks go on the checklist. Anything that only might concern the user is "unsure", which the
Today page shows under "Check these" instead of hiding it.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, time, timedelta

_I = re.IGNORECASE

_VERBS = (
    "check|test|retest|re-test|verify|validate|confirm|review|send|share|update|fix|complete|finish"
    "|submit|upload|raise|log|reply|respond|call|join|attend|prepare|create|add|look into|close"
)
_REQUEST = re.compile(
    rf"\b(?:please|pls|plz|plss|kindly)\b(?!\s+(?:find|note)\b)"
    rf"|\b(?:can|could|will|would) (?:you|u|someone|anyone|anybody|somebody)\b"
    rf"|\b(?:need|want) (?:you|u) to\b|\byou (?:need|have) to\b|\bmake sure\b"
    rf"|\bdon'?t forget\b|\bremember to\b"
    rf"|(?:^|[.!\n,:]\s*|\band )(?:{_VERBS}) (?!is\b|was\b|are\b)\w"
    r"|(?:^|[.!\n,:]\s*|\band )(?:keep (?:a )?(?:track|note)|keep (?:this|it|these|them|that)"
    r"|note (?:this|it|these|down)|track (?:this|it|these))\b"
    # Hinglish: "kar do", "bhej dena", "dekh lo", "bata do", "check karo"
    r"|\b(?:kar|kr|bhej|bta|bata|de|dekh|daal|dal|likh|bana|le|kara|karwa)\s?"
    r"(?:do|dena|dijiye|dijiyega|dijie|lo|lena|lijiye|na)\b"
    r"|\b(?:karo|kariye|karna hai|karna|bhejo|bhejna|batao|btao|batana|dekho|dekhna|dikhao)\b"
    r"|कर दो|कर देना|कीजिए|करो|करना है|भेज दो|भेजो|बता दो|बताओ|देख लो|देखो|कृपया",
    _I,
)
_URGENT = re.compile(
    r"\b(?:urgent|urgently|asap|immediately|right away|top priority|high priority|blocker"
    r"|critical|production (?:is )?down|jaldi|turant|abhi ke abhi)\b|जल्दी|तुरंत",
    _I,
)
_EVERYONE = re.compile(
    r"@(?:all|everyone)\b|\b(?:everyone|everybody|all of you|team|guys|sab log|sabhi|sab)\b|सभी",
    _I,
)
_PROMISE = re.compile(
    r"\b(?:i will|i'll|i shall|let me)\b(?! be\b)"
    r"|\b(?:kar|kr|bhej|bata|dekh|de) (?:dunga|dungi|deta|deti|leta|leti|lunga|lungi)\b"
    r"|\b(?:karunga|karungi|bhejunga|bhejungi|dekhunga|dekhungi)\b",
    _I,
)
_CUE = re.compile(
    r"\b(?:by|before|till|until|due|deadline|tak|eod|cob|eow|se pehle)\b|तक|से पहले", _I
)
_URL = re.compile(r"https?://\S+", _I)
_MENTION = re.compile(r"@(\+?\d[\d ]{7,}|\w+)")
_TOPIC = re.compile(
    r"github\.com/[\w.-]+/[\w.-]+/(?:pull|issues)/(\d{1,7})"
    r"|\b(?:pr|pull request|issue)\s*(?:no\.?\s*)?#?\s*(\d{1,7})\b|(?<![\w/&])#(\d{1,7})\b",
    _I,
)

_CLOCK = re.compile(r"\b(\d{1,2})(?:[:.](\d{2}))?\s*(am|pm|a\.m\.|p\.m\.|baje|बजे)(?!\w)", _I)
_CLOCK_24 = re.compile(r"\b([01]?\d|2[0-3]):([0-5]\d)\b")
_BARE_HOUR = re.compile(r"\b(?:by|before|till|until)\s+(\d{1,2})(?=\s*(?:$|[.,!?\n]))", _I)
_MONTHS = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]
_MONTH = r"(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*"
_DATE = re.compile(
    rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+(?:of\s+)?{_MONTH}\b|\b{_MONTH}\s+(\d{{1,2}})\b", _I
)
_WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
_WEEKDAY = re.compile(rf"\b({'|'.join(_WEEKDAYS)})\b", _I)
_DAY_WORDS = (
    (2, re.compile(r"\bday after tomorrow\b|\bparso\b|परसों", _I)),
    (1, re.compile(r"\btomorrow\b|\btmrw?\b|\btomm?orow\b|\bkal\b|कल", _I)),
    (0, re.compile(r"\btoday\b|\btonight\b|\baaj\b|\beod\b|\bcob\b|आज", _I)),
)
_SPAN = r"\s*(?:-|\u2013|\u2014|to|till|until)\s*"
_HOUR = r"\d{1,2}(?:[:.]\d{2})?"
_HALF = r"(?:am|pm|a\.m\.|p\.m\.|baje)"
# Opening hours: "Mon-Fri, 10am-6pm". "By 5-6 pm" is still a time to finish by.
_HOURS = re.compile(
    rf"(?<![\d:.-])(?<!by )(?<!before ){_HOUR}\s*{_HALF}?{_SPAN}"
    rf"(?:{_HOUR}\s*{_HALF}|\d{{1,2}}:\d{{2}})(?!\w)",
    _I,
)
_DAY = r"(?:mon|tue|wed|thu|fri|sat|sun)[a-z]*"
_DAYS = re.compile(rf"\b{_DAY}{_SPAN}{_DAY}\b", _I)
_END_OF_DAY = time(18, 0)
_YOU = "you"


@dataclass(frozen=True, slots=True)
class Verdict:
    reason: str = ""  # empty when the message doesn't seem to need the user
    unsure: bool = False
    due_at: datetime | None = None


def topic(text: str) -> str:
    """The pull request or issue a message talks about, as ``#214``."""
    match = _TOPIC.search(text)
    return f"#{next(g for g in match.groups() if g)}" if match else ""


def split_names(value: str) -> list[str]:
    return [name for part in value.split(",") if (name := " ".join(part.split()))]


def is_me(author: str, names: Sequence[str]) -> bool:
    digits = _digits(author)
    # Chats saved from WhatsApp Web call the user "You". As a word in a message it means anyone.
    return author.casefold() == _YOU or any(
        author.casefold() == name.casefold() or (len(digits) >= 8 and digits == _digits(name))
        for name in names
    )


def _digits(value: str) -> str:
    # The last ten digits: an export may or may not write the country code.
    return re.sub(r"\D", "", value)[-10:]


def _name_words(names: Sequence[str]) -> list[str]:
    """Full names and first names, longest first."""
    words = {w.casefold() for n in names if not _digits(n) for w in (n, n.split()[0])}
    return sorted((w for w in words if len(w) > 2 and w != _YOU), key=len, reverse=True)


def _asks(text: str, names: Sequence[str]) -> bool:
    """A request, also when it only starts after the user's name: "@Parth Gavli check this"."""
    plain = tagged = re.sub(r"@\+?\d[\d ]{7,}", ", ", text)
    for word in _name_words(names):
        name = re.escape(word)
        plain = re.sub(rf"(?<!\w)@?{name}(?!\w)", ",", plain, flags=_I)
        # The tag shows the full name, and the user may have given only the first one.
        tagged = re.sub(rf"(?<!\w)@{name}(?: \w+)?(?!\w)", ",", tagged, flags=_I)
    return any(_REQUEST.search(version) for version in (text, plain, tagged))


def _mentions(text: str, names: Sequence[str]) -> tuple[bool, bool]:
    """(the user is named, somebody else is tagged and the user isn't)."""
    numbers = {d for n in names if len(d := _digits(n)) >= 8}
    words = _name_words(names)
    named = any(re.search(rf"(?<!\w){re.escape(w)}(?!\w)", text, _I) for w in words)
    tags = [m[1] for m in _MENTION.finditer(text) if m[1].casefold() not in ("all", "everyone")]
    named = named or any(_digits(tag) in numbers for tag in tags if len(_digits(tag)) >= 8)
    return named, bool(tags) and not named


def due(text: str, sent_at: datetime) -> datetime | None:
    """The day and time a message names, read as the sender meant it when they wrote it."""
    text = _DAYS.sub(" ", _HOURS.sub(" ", text))
    day = None
    for offset, pattern in _DAY_WORDS:
        if pattern.search(text):
            day = sent_at.date() + timedelta(days=offset)
            break
    if day is None and (match := _DATE.search(text)):
        number, month = (match[1], match[2]) if match[1] else (match[4], match[3])
        try:
            day = sent_at.date().replace(
                month=_MONTHS.index(month[:3].lower()) + 1, day=int(number)
            )
            if (sent_at.date() - day).days > 180:  # "2 Jan", written in December
                day = day.replace(year=day.year + 1)
        except ValueError:
            day = None
    if day is None and (match := _WEEKDAY.search(text)):
        ahead = (_WEEKDAYS.index(match[1].lower()) - sent_at.weekday()) % 7
        day = sent_at.date() + timedelta(days=ahead or 7)

    at = _time(text)
    if day is None and at is None:
        return None
    result = datetime.combine(day or sent_at.date(), at or _END_OF_DAY, sent_at.tzinfo)
    if day is None and result <= sent_at:
        result += timedelta(days=1)
    return result


def _time(text: str) -> time | None:
    if match := _CLOCK.search(text):
        hour, minute, half = int(match[1]), int(match[2] or 0), match[3].lower()
        if hour > 12 or minute > 59:
            return time(hour, minute) if hour < 24 and minute < 60 else None
        if half[0] in "ap":
            return time(hour % 12 + (12 if half[0] == "p" else 0), minute)
        return time(hour + 12 if hour < 8 else hour, minute)  # "6 baje" at work is the evening
    if match := _CLOCK_24.search(text):
        return time(int(match[1]), int(match[2]))
    if (match := _BARE_HOUR.search(text)) and 1 <= int(match[1]) <= 12:
        hour = int(match[1])
        return time(hour + 12 if hour < 8 else hour)
    return None


def triage(
    text: str, sent_at: datetime, names: Sequence[str], *, mine: bool, direct: bool
) -> Verdict:
    """``mine``: the user wrote it. ``direct``: a chat with one person, so it is meant for them."""
    text = _URL.sub(" ", text)
    if not text.strip():
        return Verdict()
    when = due(text, sent_at)
    if mine:
        if _PROMISE.search(text):
            return Verdict("You said you would", unsure=True, due_at=when)
        return Verdict()

    named, for_other = _mentions(text, names)
    request = _asks(text, names)
    question = "?" in text
    deadline = when is not None and _CUE.search(text) is not None
    if not (request or deadline):
        when = None  # "we met at 6 pm" is not something to finish by 6 pm

    if for_other:
        if _URGENT.search(text):
            return Verdict("Urgent, for someone else", unsure=True, due_at=when)
        return Verdict()
    if named and request:
        return Verdict("Asked you", due_at=when)
    if named and question:
        return Verdict("Asked you a question", due_at=when)
    if direct and request:
        return Verdict("Asked you", due_at=when)
    if request and _EVERYONE.search(text):
        return Verdict("Asked everyone", due_at=when)
    checks = (
        (named, "Mentions you"),
        (_URGENT.search(text) is not None, "Marked urgent"),
        (request, "A request to the group"),
        (deadline, "Has a deadline"),
        (question and direct, "Question for you"),
        (question and len(text.split()) > 3, "Question to the group"),
    )
    for hit, reason in checks:
        if hit:
            return Verdict(reason, unsure=True, due_at=when)
    return Verdict()
