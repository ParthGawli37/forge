"""Passwords and codes are hidden before a chat is stored. Every secret here is made up."""

from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from forge_core.monitor.chat import parse
from forge_core.monitor.secrets import hide
from forge_core.monitor.triage import due

IST = ZoneInfo("Asia/Kolkata")


@pytest.mark.parametrize(
    ("text", "secrets"),
    [
        ("id- asha@example.com\npwd- Example@1234", ["asha@example.com", "Example@1234"]),
        ("uid- asha01\npwd- example", ["asha01", "example"]),
        ("ID : asha@example.com\nPassword : Blue Sky 12", ["asha@", "Blue", "Sky", "12"]),
        ('pwd: Ex,am"ple1 is for the staging site', ["am", "ple1"]),
        ("*Password:* Example@1", ["Example@1"]),
        ("Password:\nExample@1", ["Example@1"]),
        ("Password-Example@1", ["Example@1"]),
        ("the password is mango99, try it", ["mango99"]),
        ("use pwd Example@1 there", ["Example@1"]),
        ("Pass: Example@1", ["Example@1"]),
        ("Login: asha01 Password: Example@1", ["asha01", "Example@1"]),
        ("asha@example.com / Example@1", ["asha@", "Example@1"]),
        ("asha@example.com\nExample@1", ["asha@", "Example@1"]),
        ('{"user_id": "asha01", "password": "mango"}', ["asha01", "mango"]),
        ("https://asha:mango@example.com/x", ["asha", "mango"]),
        ("OTP is 482913", ["482913"]),
        ("4829 is your verification code", ["4829"]),
        ("OTP-4829", ["4829"]),
        ("OTP: 482 913", ["482", "913"]),
        ("482913", ["482913"]),
        ("key ghp_" + "a1B2" * 9, ["a1B2"]),
    ],
)
def test_secrets_are_hidden(text: str, secrets: list[str]) -> None:
    hidden = hide(text)
    assert "[hidden]" in hidden
    assert [s for s in secrets if s in hidden] == []
    assert hide(hidden) == hidden


@pytest.mark.parametrize(
    "text",
    [
        "Password: not working on the login page",
        "Reset password - page is blank",
        "password-less login is ready",
        "The password field accepts spaces",
        "Password is incorrect message is missing",
        "Pass: 12, Fail: 3",
        "Login: open the page and check the menu",
        "token-based login works",
        "OTP screen is broken, see issue 1234 and #5678",
        "Vendor ID is ABC-4821 after the OTP step",
        "PIN code 411001 is refused",
        "Invoice 48291 total is 125000",
        "Call 98765 43210",
        "id: 214 is still open",
    ],
)
def test_ordinary_messages_are_left_alone(text: str) -> None:
    assert hide(text) == text


def test_answers_to_a_question_for_a_code_or_a_password() -> None:
    text = """\
27/12/26, 5:00 pm - Asha: 4821
27/12/26, 5:30 pm - Asha: Send me the OTP
27/12/26, 5:31 pm - Ravi: 4822
27/12/26, 5:32 pm - Ravi: use 4823 now
27/12/26, 5:50 pm - Ravi: 4824
27/12/26, 6:00 pm - Asha: What is the staging password?
27/12/26, 6:01 pm - Ravi: Example@1
27/12/26, 6:30 pm - Ravi: build2
27/12/26, 6:31 pm - Ravi: IMG-1.jpg (file attached)
pwd- Example@2
"""
    messages = parse(text, IST)
    assert [m.text for m in messages] == [
        "4821",
        "Send me the OTP",
        "[hidden]",
        "use [hidden] now",
        "4824",
        "What is the staging password?",
        "[hidden]",
        "build2",
        "pwd- [hidden]",
    ]
    assert [m.key for m in parse(text, IST)] == [m.key for m in messages]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Please add the office hours, Mon\u2013Fri, 10am\u20136pm", None),
        ("Please show 10:00 - 18:00 on the page", None),
        ("Please show Monday to Friday, 10 to 6 pm", None),
        ("Please finish by 5-6 pm", (28, 18)),
        ("Hours are 10am-6pm, please finish by 4 pm", (28, 16)),
        ("Please check tomorrow, 10am to 6pm", (29, 18)),
    ],
)
def test_opening_hours_are_not_a_due_time(text: str, expected: tuple[int, int] | None) -> None:
    when = due(text, datetime(2026, 12, 28, 12, 0, tzinfo=IST))
    assert (when and (when.day, when.hour)) == expected
