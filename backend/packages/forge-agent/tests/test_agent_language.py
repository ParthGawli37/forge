import json
from pathlib import Path

import pytest

from forge_agent.language import load_scenario, parse_line, parse_scenario, to_plain_language
from forge_agent.steps import MASK, Action, ScenarioError, Step, scenario_from_dict

EXAMPLES = Path(__file__).parents[1] / "examples" / "society-billing"


@pytest.mark.parametrize(
    ("line", "action", "target", "value"),
    [
        ("open https://example.com/a?b=1", Action.OPEN, None, "https://example.com/a?b=1"),
        ("Go to http://localhost:3000", Action.OPEN, None, "http://localhost:3000"),
        ('type "parth" into "Username"', Action.FILL, "Username", "parth"),
        ('Enter "x" in "Search"', Action.FILL, "Search", "x"),
        ('fill "Username" with "parth"', Action.FILL, "Username", "parth"),
        ('select "Maharashtra" in "State"', Action.SELECT, "State", "Maharashtra"),
        ('choose "B" from "Wing"', Action.SELECT, "Wing", "B"),
        ('check "I agree"', Action.CHECK, "I agree", None),
        ('tick "I agree"', Action.CHECK, "I agree", None),
        ('uncheck "Newsletter"', Action.UNCHECK, "Newsletter", None),
        ('click "Sign in"', Action.CLICK, "Sign in", None),
        ('tap on "Pay now"', Action.CLICK, "Pay now", None),
        ('press "Enter"', Action.PRESS, None, "Enter"),
        ('press "Enter" in "Search"', Action.PRESS, "Search", "Enter"),
        ('expect text "Welcome"', Action.EXPECT_TEXT, None, "Welcome"),
        ('verify the page shows "Paid"', Action.EXPECT_TEXT, None, "Paid"),
        ('expect no text "Error"', Action.EXPECT_NO_TEXT, None, "Error"),
        ('check that the page does not show "Due"', Action.EXPECT_NO_TEXT, None, "Due"),
        ('expect "Family bills" to be visible', Action.EXPECT_VISIBLE, "Family bills", None),
        ('expect url contains "/dashboard"', Action.EXPECT_URL, None, "/dashboard"),
        ('expect title "Home"', Action.EXPECT_TITLE, None, "Home"),
        ("wait 2 seconds", Action.WAIT, None, "2"),
        ("wait 0.5s", Action.WAIT, None, "0.5"),
        ('screenshot "after login"', Action.SCREENSHOT, None, "after login"),
        ("take a screenshot", Action.SCREENSHOT, None, None),
        (r'click "Say \"hi\""', Action.CLICK, 'Say "hi"', None),
        ('launch app "com.demo.bills"', Action.LAUNCH, None, "com.demo.bills"),
        (
            "open app com.demo.bills/.MainActivity",
            Action.LAUNCH,
            None,
            "com.demo.bills/.MainActivity",
        ),
        ("swipe up", Action.SWIPE, None, "up"),
        ("Swipe Left", Action.SWIPE, None, "Left"),
        ('scroll to "Bill 20"', Action.SCROLL_TO, "Bill 20", None),
        ("press back", Action.PRESS, None, "back"),
        ("go home", Action.PRESS, None, "home"),
    ],
)
def test_each_pattern_parses(
    line: str, action: Action, target: str | None, value: str | None
) -> None:
    step = parse_line(line, 1)
    assert step == Step(action, target, value, line=1)


def test_blank_lines_and_comments_are_ignored() -> None:
    assert parse_line("   ") is None
    assert parse_line("# a note") is None


def test_unknown_line_names_the_line_and_suggests_a_pattern() -> None:
    with pytest.raises(ScenarioError) as err:
        parse_scenario('open https://a.test\nclik "Sign in"\n')
    assert err.value.line == 2
    assert 'Did you mean: click "Button or link"' in str(err.value)


@pytest.mark.parametrize(
    "url", ["file:///etc/passwd", "chrome://settings", "javascript:alert(1)", "example.com"]
)
def test_only_web_addresses_can_be_opened(url: str) -> None:
    with pytest.raises(ScenarioError, match="only http"):
        parse_line(f"open {url}")


@pytest.mark.parametrize("seconds", ["31", "1000"])
def test_wait_is_capped(seconds: str) -> None:
    with pytest.raises(ScenarioError, match="0 to 30"):
        parse_line(f"wait {seconds} seconds")


def test_scenario_header_names_the_scenario() -> None:
    s = parse_scenario('scenario: Login works\nopen https://a.test\nclick "Go"\n')
    assert s.name == "Login works"
    assert [x.action for x in s.steps] == [Action.OPEN, Action.CLICK]


def test_empty_scenario_is_refused() -> None:
    with pytest.raises(ScenarioError, match="no steps"):
        parse_scenario("# nothing here\n")


def test_secret_values_come_from_the_environment_and_never_show() -> None:
    step = parse_line('type "${env:APP_PASSWORD}" into "Password"')
    assert step is not None and step.is_secret
    assert step.resolved_value({"APP_PASSWORD": "hunter22"}) == "hunter22"
    assert "hunter22" not in step.describe() and MASK in step.describe()
    with pytest.raises(ScenarioError, match="APP_PASSWORD is not set"):
        step.resolved_value({})


def test_literal_values_typed_into_password_like_fields_are_masked() -> None:
    for target in ("Password", "OTP", "PIN", "API key"):
        step = parse_line(f'type "hunter22" into "{target}"')
        assert step is not None
        assert "hunter22" not in step.describe()
    # Any typed value is masked until a driver confirms the field is not a password field.
    plain = parse_line('type "parth" into "Username"')
    assert plain is not None and "parth" not in plain.describe()
    assert "parth" in plain.describe(reveal=True)
    alias = parse_line('type "hunter22" into "css=#pw"')
    assert alias is not None and "hunter22" not in alias.describe()


def test_secrets_cannot_be_used_outside_a_field() -> None:
    with pytest.raises(ScenarioError, match="only be typed"):
        parse_line('expect text "${env:APP_PASSWORD}"')


def test_plain_language_round_trips() -> None:
    for path in EXAMPLES.glob("*.forge"):
        original = load_scenario(path)
        again = parse_scenario(to_plain_language(original))
        assert again.name == original.name
        assert [s.to_dict() for s in again.steps] == [s.to_dict() for s in original.steps]


def test_json_scenarios_load_and_validate(tmp_path: Path) -> None:
    good = tmp_path / "s.json"
    good.write_text(
        json.dumps({"name": "J", "steps": [{"action": "open", "value": "https://a.test"}]})
    )
    assert load_scenario(good).steps[0].value == "https://a.test"
    with pytest.raises(ScenarioError, match="unknown action"):
        scenario_from_dict({"steps": [{"action": "rm -rf"}]})
    with pytest.raises(ScenarioError, match="needs a target"):
        scenario_from_dict({"steps": [{"action": "click"}]})
    bad = tmp_path / "bad.json"
    bad.write_text("{nope")
    with pytest.raises(ScenarioError, match="not valid JSON"):
        load_scenario(bad)


def test_multiline_values_round_trip_on_one_line() -> None:
    from forge_agent.steps import Scenario

    tricky = 'first\nsecond\tend "quoted" back\\slash\u2028para\u2029x\x0by\x85z'
    original = Scenario("m", [Step(Action.FILL, "Notes", tricky)])
    text = to_plain_language(original)
    assert len(text.strip().split("\n")) == 2  # header and one step
    assert parse_scenario(text).steps[0].value == tricky


@pytest.mark.parametrize(
    "line", ['launch app "not a package"', 'launch app "com"', "swipe sideways"]
)
def test_android_steps_are_validated(line: str) -> None:
    with pytest.raises(ScenarioError):
        parse_line(line, 1)


def test_android_steps_round_trip() -> None:
    text = 'launch app "com.demo/.Main"\nswipe down\nscroll to "Bill 9"\npress back\n'
    scenario = parse_scenario(text)
    again = parse_scenario(to_plain_language(scenario)).steps
    assert [(s.action, s.target, s.value) for s in again] == [
        (s.action, s.target, s.value) for s in scenario.steps
    ]
    assert [s.describe() for s in scenario.steps] == [
        'Launch the app "com.demo/.Main"',
        "Swipe down",
        'Scroll to "Bill 9"',
        'Press "back"',
    ]
