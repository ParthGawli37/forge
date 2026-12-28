"""Hides passwords, login names and one-time codes in what people wrote, before it is stored.

Rules can't recognise every secret, so they lean towards hiding: a lost word in a stored copy costs
little, because the original message is still where it was sent.

Every repeat has a limit, so a long line without spaces can't make the search slow.
"""

import re
from datetime import datetime, timedelta

HIDDEN = "[hidden]"

_I = re.IGNORECASE
_GAP = r"[ \t]{0,20}"
_SPACE = r"[ \t]{1,20}"
_LABELS = (
    r"(?:pass\s?words?|pass\s?codes?|passwd|pswd|pwd|psw|api[ _-]?key|access[ _-]?key"
    r"|auth[ _-]?token|access[ _-]?token|पासवर्ड)"
)
# These also mean other things ("Pass: 12"), so only what looks like a password is hidden.
_WEAK_LABELS = r"(?:pass|pw|token|secret)"
_LOGIN_LABELS = r"(?:uid|user[ _-]?id|user\s?name|login[ _-]?id)"
_BEFORE = r"(?<![A-Za-z0-9])"
_MARKS = r"[*_~`\"']{0,4}"  # WhatsApp's bold and italics, and quotes in JSON
_MIXED = r"(?=\S{0,99}\d)(?=\S{0,99}[A-Za-z@#$!%^&*])\S{4,300}"
# A dash inside a word ("password-less") separates nothing.
_SEPARATOR = (
    rf"{_MARKS}{_GAP}(?::-|[:=]{{1,3}}>?|[-\u2013\u2014]{{1,3}}>?(?=\s|{_MIXED}))"
    rf"{_GAP}\n?{_GAP}{_MARKS}"
)
# "Password: not working" reports a problem. It doesn't give a password.
_NO_VALUE = (
    r"(?!(?:not|no|is|are|was|should|must|can|cannot|can't|does|doesn't|did|didn't|field|reset"
    r"|change|changed|page|screen|wrong|incorrect|invalid|required|missing|blank|empty|the|same"
    r"|working|visible|expired|correct|ok|done|protected|and|or|for|to|in|on|also|now|already"
    r"|being|saved|accepted|different|updated)(?![\w@#$!]))"
)
_PASSWORD_LINE = re.compile(
    rf"(^[^\w\n]{{0,20}}(?:\w{{1,40}}{_SPACE})?{_LABELS}{_SEPARATOR}){_NO_VALUE}"
    r"(?=.{0,200}[\d@#$!])(\S{1,300}(?:[ \t]{1,20}\S{1,300}){0,2})[ \t]{0,20}$",
    _I | re.MULTILINE,
)
_PASSWORD = re.compile(rf"({_BEFORE}{_LABELS}{_SEPARATOR}){_NO_VALUE}(\S{{1,300}})", _I)
_PASSWORD_IS = re.compile(
    rf"({_BEFORE}{_LABELS}{_SPACE}(?:is|hai|=){_SPACE}{_MARKS}){_NO_VALUE}(\S{{1,300}})",
    _I,
)
# "pwd Example@1": no separator, so only what looks like a password.
_PASSWORD_THEN = re.compile(rf"({_BEFORE}{_LABELS}{_GAP}\n?{_GAP})({_MIXED})", _I)
_WEAK = re.compile(
    rf"({_BEFORE}{_WEAK_LABELS}(?:{_SEPARATOR}|{_SPACE}(?:is{_SPACE})?))({_MIXED})", _I
)
_LOGIN = re.compile(rf"({_BEFORE}{_LOGIN_LABELS}{_SEPARATOR}){_NO_VALUE}([^\s\"',]{{1,300}})", _I)
_ID = re.compile(
    rf"({_BEFORE}(?:e?mail|id|user|login|mobile|phone){_SEPARATOR})([^\s\"',]{{1,300}})", _I
)
_ID_EMAIL = re.compile(
    rf"({_BEFORE}(?:e?mail|id){_SEPARATOR})([^\s\"',@]{{1,100}}@[^\s\"',]{{1,300}})", _I
)
# "asha@example.com / Example@1"
_PAIR = re.compile(
    rf"[\w.+-]{{1,100}}@[\w-]{{1,100}}\.[\w.-]{{1,100}}{_GAP}[/|,:\n]{_GAP}(?!https?:)({_MIXED})"
)
_IN_URL = re.compile(r"(\b[a-z][a-z0-9+.-]{0,20}://)[^\s/@:]{1,200}:[^\s/@]{1,200}@", _I)
_KEYS = re.compile(
    r"\b(?:gh[pousr]_\w{20,300}|github_pat_\w{20,300}|pk_\d+_\w{20,300}|sk-[\w-]{20,300}"
    r"|AKIA[A-Z0-9]{16}|xox[abprs]-[\w-]{10,300}|AIza[\w-]{30,300}|eyJ[\w-]{8,3000}\.[\w-]{8,3000}\.[\w-]{1,3000})"
)

_CODE_WORDS = re.compile(
    r"(?<![A-Za-z])(?:otps?|one[- ]time (?:pass(?:word|code)|code|pin)|(?:verification|security"
    r"|login|auth(?:entication)?) (?:code|pin)|2fa|m?pin(?!\s?code))(?![A-Za-z])|ओटीपी",
    _I,
)
_CODE = re.compile(
    r"(?<![\w#/.])(?:(?<![A-Za-z]-)|(?<=otp-))"
    r"(?<!issue )(?<!ticket )(?<!bug )(?<!pr )(?:\d{4,8}|\d{3}[ -]\d{3})(?![\w/]|\.\d)",
    _I,
)
_BARE_CODE = re.compile(r"\W*(?:\d{6}|\d{3}[ -]\d{3})\W*")
_ASKS_PASSWORD = re.compile(rf"{_BEFORE}(?:{_LABELS}|credentials?|creds?)(?![A-Za-z])", _I)
_BARE_PASSWORD = re.compile(rf"\s*{_MIXED}\s*")
_ANSWERED_WITHIN = timedelta(minutes=10)
_SHORT = 4  # words


def hide(text: str) -> str:
    """The text with ``[hidden]`` in place of secrets. Hiding twice changes nothing more."""
    text = _IN_URL.sub(rf"\1{HIDDEN}@", text)
    text = _KEYS.sub(HIDDEN, text)
    start = text
    for pattern in (_PASSWORD_LINE, _PASSWORD, _PASSWORD_IS, _PASSWORD_THEN, _WEAK):
        text = pattern.sub(rf"\1{HIDDEN}", text)
    text = _PAIR.sub(HIDDEN, text)
    if text != start or HIDDEN in text:
        text = _ID.sub(rf"\1{HIDDEN}", text)  # the other half of a login
    text = _LOGIN.sub(rf"\1{HIDDEN}", text)
    text = _ID_EMAIL.sub(rf"\1{HIDDEN}", text)
    if _CODE_WORDS.search(text) or _BARE_CODE.fullmatch(text):
        text = _CODE.sub(HIDDEN, text)
    return text


def mentions_password(text: str) -> bool:
    return _ASKS_PASSWORD.search(text) is not None


class ChatHider:
    """Reads a chat in order, because "482913" is a code when someone just asked for one."""

    def __init__(self) -> None:
        self._code: datetime | None = None
        self._password: datetime | None = None

    def hide(self, text: str, sent_at: datetime) -> str:
        hidden = hide(text)
        if self._recent(self._code, sent_at) and len(text.split()) <= _SHORT:
            hidden = _CODE.sub(HIDDEN, hidden)
        if self._recent(self._password, sent_at) and _BARE_PASSWORD.fullmatch(hidden):
            hidden = HIDDEN
        if _CODE_WORDS.search(text):
            self._code = sent_at
        if mentions_password(text):
            self._password = sent_at
        return hidden

    @staticmethod
    def _recent(asked: datetime | None, now: datetime) -> bool:
        return asked is not None and abs(now - asked) <= _ANSWERED_WITHIN
