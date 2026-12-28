"""Reading WhatsApp exports and deciding what needs the user. All chats here are made up."""

from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from forge_core.monitor.chat import ChatFormatError, parse
from forge_core.monitor.triage import due, is_me, split_names, topic, triage

IST = ZoneInfo("Asia/Kolkata")
SENT = datetime(2026, 12, 23, 10, 0, tzinfo=IST)  # a Wednesday
ME = ["Parth Gavli", "+91 98765 43210"]

ANDROID = """\
26/12/26, 5:34\u202fpm - Messages and calls are end-to-end encrypted. Tap to learn more.
26/12/26, 5:35\u202fpm - Asha created group "QA: all"
26/12/26, 5:36\u202fpm - Asha: Hello
second line: with a colon

26/12/26, 5:37 pm - Asha: ok
26/12/26, 5:37 pm - Asha: ok
26/12/26, 12:05 am - Ravi: spec v2 (final).pdf (file attached)
Please read
26/12/26, 5:38 pm - Ravi: This message was deleted
27/12/26, 9:00 am - Ravi: Fixed <This message was edited>
"""


def test_android_export() -> None:
    messages = parse(ANDROID, IST)
    assert [(m.author, m.text, m.file) for m in messages] == [
        ("Asha", "Hello\nsecond line: with a colon", None),
        ("Asha", "ok", None),
        ("Asha", "ok", None),
        ("Ravi", "Please read", "spec v2 (final).pdf"),
        ("Ravi", "Fixed", None),
    ]
    assert messages[0].sent_at == datetime(2026, 12, 26, 17, 36, tzinfo=IST)
    assert messages[3].sent_at.hour == 0
    assert len({m.key for m in messages}) == 5
    # The next export gives every message the same key, also when it leaves the files out.
    later = ANDROID.replace("spec v2 (final).pdf (file attached)", "<Media omitted>")
    again = parse(later + "27/12/26, 9:01 am - Asha: New\n", IST)
    assert [m.key for m in again][:5] == [m.key for m in messages]
    assert again[3].omitted and again[3].file is None


def test_iphone_export() -> None:
    text = (
        "\ufeff[26/12/2026, 5:34:10 PM] QA Group: \u200eMessages and calls are encrypted.\n"
        "[26/12/2026, 5:35:11 PM] ~\u00a0Asha: Hi @\u2068Parth Gavli\u2069\n"
        "\u200e[26/12/2026, 5:36:12 PM] Asha: spec.pdf • 2 pages \u200e<attached: 0001-spec.pdf>\n"
        "\u200e[26/12/2026, 17:37:12] Asha: \u200eimage omitted\n"
    )
    messages = parse(text, IST)
    assert [(m.author, m.text, m.file, m.omitted) for m in messages] == [
        ("Asha", "Hi @Parth Gavli", None, False),
        ("Asha", "spec.pdf • 2 pages", "0001-spec.pdf", False),
        ("Asha", "", None, True),
    ]
    assert messages[0].sent_at == datetime(2026, 12, 26, 17, 35, 11, tzinfo=IST)


def test_a_chat_saved_from_whatsapp_web() -> None:
    text = """\
Messages and calls are encrypted.
[12/24/26, 9:00:00 AM] - Asha added You: hello
[12/24/26, 9:01:00 AM] You: [Forwarded] <video omitted>
[12/24/26, 9:02:00 AM] Asha: <image omitted> @Parth Gavli Keep Track
[12/24/26, 9:02:01 AM] Asha: <image omitted> @Parth Gavli Keep Track
[12/24/26, 9:02:02 AM] Asha: <image omitted>
[12/24/26, 9:02:02 AM] Asha: <image omitted>
[12/24/26, 9:03:00 AM] Asha: <album message>
[12/24/26, 9:04:00 AM] Asha: <document omitted> plan.pdf
second line
[12/24/26, 9:05:00 AM] Asha: ok
[12/24/26, 9:05:01 AM] Asha: ok
[12/24/26, 9:09:00 AM] Asha: <image omitted> @Parth Gavli Keep Track
"""
    messages = parse(text, IST)
    assert [(m.author, m.text, m.omitted) for m in messages] == [
        ("You", "", True),
        ("Asha", "@Parth Gavli Keep Track", True),
        ("Asha", "", True),
        ("Asha", "", True),
        ("Asha", "plan.pdf\nsecond line", True),
        ("Asha", "ok", False),
        ("Asha", "ok", False),
        ("Asha", "@Parth Gavli Keep Track", True),
    ]
    assert messages[0].sent_at.month == 12
    assert [m.key for m in parse(text, IST)] == [m.key for m in messages]


@pytest.mark.parametrize(
    ("lines", "day"),
    [
        (["12/26/26, 5:34 PM - A: x"], (12, 26)),  # only fits month first
        (["11/12/26, 17:34 - A: x"], (12, 11)),  # both fit: day first, as in India
        (["9/30/26, 17:34 - A: x", "10/1/26, 9:00 - A: y"], (9, 30)),
        (["2026-12-26, 17:34 - A: x"], (12, 26)),
        (["26.12.26, 17:34 - A: x"], (12, 26)),
    ],
)
def test_date_orders(lines: list[str], day: tuple[int, int]) -> None:
    first = parse("\n".join(lines), IST)[0].sent_at
    assert (first.month, first.day) == day


def test_an_attachment_is_recognised_in_another_phone_language() -> None:
    line = "26/12/26, 17:34 - Asha: IMG-1.jpg (संलग्न फ़ाइल)"
    assert parse(line, IST, {"IMG-1.jpg"})[0].file == "IMG-1.jpg"


def test_other_text_is_refused() -> None:
    with pytest.raises(ChatFormatError, match="Export chat"):
        parse("just some notes\n12/12 - lunch", IST)


@pytest.mark.parametrize(
    ("text", "reason", "unsure"),
    [
        ("@Parth Gavli please check the login page", "Asked you", False),
        ("Parth, test the build", "Asked you", False),
        ("parth ye bug check kar do", "Asked you", False),
        ("@919876543210 bhej dena", "Asked you", False),
        ("Parth is the build ready?", "Asked you a question", False),
        ("Team, please update your sheets", "Asked everyone", False),
        ("sab log report bhejo", "Asked everyone", False),
        ("@Parth Gavli Keep Track", "Asked you", False),
        ("@Parth keep this in tracking list", "Asked you", False),
        ("@Parth Gavli check login once", "Asked you", False),
        ("@+91 98765 43210 note this down", "Asked you", False),
        ("Keep this in the tracking list", "A request to the group", True),
        ("The app should keep track of orders", "", False),
        ("Good work by Parth", "Mentions you", True),
        ("please retest the cart", "A request to the group", True),
        ("isko dekh lo", "A request to the group", True),
        ("login wala check karo", "A request to the group", True),
        ("ये रिपोर्ट भेज दो", "A request to the group", True),
        ("Payment is failing, urgent", "Marked urgent", True),
        ("Release is due tomorrow", "Has a deadline", True),
        ("same issue again on that screen?", "Question to the group", True),
        # Not for the user, or nothing to do.
        ("@Ravi please check this", "", False),
        ("Please find attached the report", "", False),
        ("Good morning", "", False),
        ("ok?", "", False),
        ("Parthiv will join us", "", False),
        ("We met at 6 pm", "", False),
        ("https://example.com/please/check?x=1", "", False),
        ("The test is green", "", False),
    ],
)
def test_group_messages(text: str, reason: str, unsure: bool) -> None:
    verdict = triage(text, SENT, ME, mine=False, direct=False)
    assert (verdict.reason, verdict.unsure) == (reason, unsure)


def test_personal_chats_and_own_messages() -> None:
    assert triage("please send the report", SENT, ME, mine=False, direct=True).reason == "Asked you"
    question = triage("kab aa rahe ho?", SENT, ME, mine=False, direct=True)
    assert (question.reason, question.unsure) == ("Question for you", True)
    promise = triage("I'll send it by 6 pm", SENT, ME, mine=True, direct=True)
    assert (promise.reason, promise.unsure) == ("You said you would", True)
    assert promise.due_at == SENT.replace(hour=18)
    assert triage("please check", SENT, ME, mine=True, direct=True).reason == ""


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("by 6 pm", (23, 18, 0)),
        ("by 6:30pm today", (23, 18, 30)),
        ("6 baje tak", (23, 18, 0)),
        ("by 6", (23, 18, 0)),
        ("by 9 am", (24, 9, 0)),  # nine has passed, so tomorrow
        ("before 17:45", (23, 17, 45)),
        ("kal tak bhej dena", (24, 18, 0)),
        ("tomorrow 11 am", (24, 11, 0)),
        ("day after tomorrow", (25, 18, 0)),
        ("EOD", (23, 18, 0)),
        ("by Friday", (25, 18, 0)),
        ("by Wednesday", (30, 18, 0)),
        ("before 28th Dec", (28, 18, 0)),
        ("by Dec 28, 4 pm", (28, 16, 0)),
    ],
)
def test_due_times(text: str, expected: tuple[int, int, int]) -> None:
    when = due(text, SENT)
    assert when is not None
    assert (when.day, when.hour, when.minute) == expected


def test_due_edge_cases() -> None:
    january = due("by 2 Jan", SENT)
    assert january is not None and (january.year, january.month) == (2027, 1)
    for text in ("no date here", "by 31 Feb", "by 6 people", "version 2.10", "99:99"):
        assert due(text, SENT) is None, text


def test_topics_and_names() -> None:
    assert topic("see https://github.com/acme/shop/pull/214/files") == "#214"
    assert topic("PR 214 is ready") == topic("issue #214") == topic("(#214)") == "#214"
    assert topic("room 214, https://x.io/a#12") == ""
    names = split_names(" Parth  Gavli , ,+91 98765 43210")
    assert names == ME
    assert is_me("parth gavli", names) and is_me("+91 98765 43210", names)
    assert not is_me("Parth", names)


def test_a_tag_with_a_surname_the_user_did_not_give() -> None:
    asked = triage("@Parth Gavli Keep Track", SENT, ["Parth"], mine=False, direct=False)
    assert (asked.reason, asked.unsure) == ("Asked you", False)
    thanks = triage("@Parth Gavli thanks", SENT, ["Parth"], mine=False, direct=False)
    assert thanks.unsure


def test_you_is_the_author_but_not_a_mention() -> None:
    assert is_me("You", ME)
    for names in (ME, ["You", *ME]):
        thanks = triage("Thank you, all done", SENT, names, mine=False, direct=False)
        assert thanks.reason == ""
