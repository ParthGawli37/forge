"""The Android driver against a fake device that behaves like a small app
(``forge_agent.fake_android``)."""

from __future__ import annotations

from pathlib import Path

import pytest

from forge_agent.android import KEYS, AndroidDriver
from forge_agent.driver import Outcome, StepFailed
from forge_agent.fake_android import HEIGHT, WIDTH, E, FakeApp, button, render, text
from forge_agent.language import parse_scenario
from forge_agent.runner import Status, run_scenario
from forge_agent.steps import MASK, Action, Step
from forge_agent.uia import (
    CLICK,
    FIELD,
    Ambiguous,
    SourceError,
    find,
    interesting,
    parse_source,
    suggest,
)


class Clock:
    """Virtual time: sleeping advances it, so timeouts are exact and tests do not wait."""

    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += seconds


@pytest.fixture
def app() -> FakeApp:
    return FakeApp()


@pytest.fixture
def driver(app: FakeApp) -> AndroidDriver:
    clock = Clock()
    return AndroidDriver(app, device="emulator-5554", timeout_s=0.5, sleep=clock.sleep, clock=clock)


def step(line: str) -> Step:
    return parse_scenario(line).steps[0]


def do(driver: AndroidDriver, line: str) -> Outcome:
    parsed = step(line)
    return driver.perform(parsed, parsed.value)


# ---- reading the screen -------------------------------------------------------------------


def test_the_hierarchy_is_parsed_with_positions_and_paths(app: FakeApp) -> None:
    screen = parse_source(app.source())
    sign_in = next(n for n in screen.nodes if n.text == "Sign in")
    assert sign_in.xpath.startswith("/hierarchy/android.widget.FrameLayout[1]/")
    assert sign_in.xpath.endswith("android.widget.Button[1]")
    assert sign_in.clickable and sign_in.id_name == "sign_in"
    password = next(n for n in screen.nodes if n.password)
    assert password.editable and password.hint == "Password"


@pytest.mark.parametrize(
    "bad",
    [
        "not xml",
        '<!DOCTYPE x [<!ENTITY a "aaaa">]><hierarchy>&a;</hierarchy>',
    ],
)
def test_bad_hierarchies_are_refused(bad: str) -> None:
    with pytest.raises(SourceError):
        parse_source(bad)


@pytest.mark.parametrize(
    ("target", "strategies", "expected", "how"),
    [
        ("Sign in", CLICK, "Sign in", "exact text"),
        ("sign  IN", CLICK, "Sign in", "exact text"),
        ("Help", CLICK, "Help", "accessibility label"),
        ("Remember", CLICK, "remember", "resource id"),
        ("member m", CLICK, "Remember me", "text containing"),
        ("id=sign_in", CLICK, "Sign in", "id="),
        ("Email", FIELD, "email", "label"),
        ("Password", FIELD, "password", "hint"),
        ("com.demo:id/email", FIELD, "email", "resource id"),
    ],
)
def test_targets_are_found_by_the_first_unique_strategy(
    app: FakeApp, target: str, strategies: list, expected: str, how: str
) -> None:
    found = find(parse_source(app.source()), target, strategies)
    assert found is not None
    node, label = found
    assert expected in (node.text, node.desc, node.id_name)
    assert label == how


def test_two_matches_are_refused_not_guessed(app: FakeApp) -> None:
    with pytest.raises(Ambiguous) as many:
        find(parse_source(app.source()), "Sign", CLICK)
    assert len(many.value.matches) == 2


def test_hidden_and_offscreen_nodes_are_ignored() -> None:
    xml = render(
        [
            button("Pay", displayed="false"),
            button("Pay", bounds=f"[0,{HEIGHT + 10}][{WIDTH},{HEIGHT + 90}]"),
            button("Pay"),
        ]
    )
    found = find(parse_source(xml), "Pay", CLICK)
    assert found is not None and found[0].bounds[1] < HEIGHT


# ---- steps --------------------------------------------------------------------------------


def test_sign_in_flow_runs_end_to_end(app: FakeApp, driver: AndroidDriver, tmp_path: Path) -> None:
    scenario = parse_scenario(
        "\n".join(
            [
                "scenario: Sign in on Android",
                'launch app "com.demo/.LoginActivity"',
                'type "parth@example.com" into "Email"',
                'type "${env:APP_PASSWORD}" into "Password"',
                'check "Remember me"',
                'select "Mumbai" in "id=city"',
                'tap "Sign in"',
                'expect text "Hello, parth"',
                'scroll to "Bill 20"',
                'tap "Bill 20"',
                "press back",
                'expect "Welcome back" to be visible',
            ]
        )
    )
    result = run_scenario(scenario, driver, tmp_path, env={"APP_PASSWORD": "s3cret!"})
    assert result.status is Status.PASSED, [(s.description, s.error) for s in result.steps]
    assert app.launched == [("com.demo", ".LoginActivity")]
    assert app.remember and app.city == "Mumbai"
    assert app.keys == [KEYS["back"]]
    assert result.driver == "android:emulator-5554"
    assert result.steps[2].description == f'Type "{MASK}" into "Password"'
    assert result.steps[1].description == 'Type "parth@example.com" into "Email"'
    assert result.steps[1].found_by == "label" and result.steps[3].found_by == "exact text"
    assert result.steps[-1].location == "com.demo/.LoginActivity"
    assert (tmp_path / "shots" / "06-click.png").read_bytes().endswith(b"home")
    assert "s3cret!" not in str(result.to_dict())


def test_a_tap_on_a_label_taps_its_row(app: FakeApp, driver: AndroidDriver) -> None:
    do(driver, 'tap "Remember me"')
    assert app.clicks == ['LinearLayout "remember_row"'] and app.remember


def test_check_is_idempotent_and_verified(app: FakeApp, driver: AndroidDriver) -> None:
    app.remember = True
    outcome = do(driver, 'check "Remember me"')
    assert outcome.note == "already on" and app.clicks == []
    do(driver, 'uncheck "Remember me"')
    assert not app.remember


def test_a_disabled_button_is_not_tapped(app: FakeApp, driver: AndroidDriver) -> None:
    with pytest.raises(StepFailed, match="disabled"):
        do(driver, 'tap "Delete account"')
    assert app.clicks == []


def test_ambiguous_taps_fail_and_name_the_matches(app: FakeApp, driver: AndroidDriver) -> None:
    with pytest.raises(StepFailed, match=r'matches 2 visible elements.*Button "Sign in"'):
        do(driver, 'tap "Sign"')
    assert app.clicks == []


def test_a_missing_element_fails_after_the_timeout(driver: AndroidDriver) -> None:
    with pytest.raises(StepFailed, match='could not find "Pay now"'):
        do(driver, 'tap "Pay now"')


def test_a_moving_element_is_read_again_before_acting(app: FakeApp, driver: AndroidDriver) -> None:
    app.move_next_rect = 1
    do(driver, 'tap "Help"')
    assert app.clicks == ['ImageButton "Help"']


def test_an_element_that_keeps_moving_is_never_tapped(app: FakeApp, driver: AndroidDriver) -> None:
    app.move_next_rect = 10_000
    with pytest.raises(StepFailed, match="kept changing"):
        do(driver, 'tap "Help"')
    assert app.clicks == []


def test_scrolling_stops_at_the_end_of_the_list(app: FakeApp, driver: AndroidDriver) -> None:
    app.screen_name = "home"
    with pytest.raises(StepFailed, match='"Bill 99" never appeared'):
        do(driver, 'scroll to "Bill 99"')
    assert app.scroll == 22


def test_expect_no_text_and_swipes(app: FakeApp, driver: AndroidDriver) -> None:
    do(driver, 'expect no text "Error"')
    with pytest.raises(StepFailed, match="the screen shows"):
        do(driver, 'expect no text "welcome"')
    app.screen_name = "home"
    do(driver, "swipe up")
    assert app.scroll == 4


def test_unknown_keys_and_browser_only_steps_fail_clearly(driver: AndroidDriver) -> None:
    with pytest.raises(StepFailed, match='no key "F13"'):
        do(driver, 'press "F13"')
    with pytest.raises(StepFailed, match="no address bar"):
        do(driver, 'expect url contains "/home"')


def test_open_sends_only_web_links(app: FakeApp, driver: AndroidDriver) -> None:
    do(driver, "open https://example.com/bills?id=1")
    assert app.links == ["https://example.com/bills?id=1"]


def test_a_secret_on_screen_withholds_the_screenshot(
    app: FakeApp, driver: AndroidDriver, tmp_path: Path
) -> None:
    app.values["password"] = "s3cret!"
    assert driver.screenshot(tmp_path / "a.png", frozenset({"s3cret!"}))  # dots only
    app.echo_password = True
    assert not driver.screenshot(tmp_path / "b.png", frozenset({"s3cret!"}))
    assert not (tmp_path / "b.png").exists()


def test_typing_into_a_password_field_is_sensitive(driver: AndroidDriver) -> None:
    outcome = driver.perform(Step(Action.FILL, "id=password", "hunter2"), "hunter2")
    assert outcome.sensitive


def test_crashes_become_evidence_and_close_ends_the_session(
    app: FakeApp, driver: AndroidDriver
) -> None:
    app.crashes = ["FATAL EXCEPTION: main"]
    assert driver.evidence().page_errors == ["FATAL EXCEPTION: main"]
    driver.close()
    assert app.closed


# ---- inspect ------------------------------------------------------------------------------


def test_inspect_suggests_a_line_that_finds_each_element(app: FakeApp) -> None:
    screen = parse_source(app.source())
    lines = {suggest(screen, n) for n in interesting(screen)}
    assert 'tap "Sign in"' in lines
    assert 'type "..." into "Password"' in lines
    assert 'tap "Help"' in lines
    assert 'check "Remember me"' in lines  # named by the label beside it
    assert 'tap "Remember me"' in lines  # the row, named by the text inside it
    assert 'type "..." into "Email"' in lines  # the label in front of the field
    assert not any(line.endswith("# not unique") for line in lines)


def test_a_replaced_element_at_the_same_place_is_not_tapped(
    app: FakeApp, driver: AndroidDriver
) -> None:
    app.swap_on_attribute = "Sign in"
    with pytest.raises(StepFailed, match="kept changing"):
        do(driver, 'tap "Sign in"')
    assert app.clicks == []


def test_only_a_missing_label_reads_as_null(app: FakeApp, driver: AndroidDriver) -> None:
    """UiAutomator2 sends a missing content-desc as "null" (seen live on BlueStacks); that
    must not block a tap, but text that changed to "null" is still a change."""
    do(driver, 'tap "Remember me"')  # its row has no label: "null" from the device
    assert app.clicks
    app.clicks.clear()
    app.literal_null_text = True
    with pytest.raises(StepFailed, match="kept changing"):
        do(driver, 'tap "Remember me"')
    assert app.clicks == []


def test_the_timeout_counts_elapsed_time_not_screen_reads(app: FakeApp) -> None:
    clock = Clock()
    reads = 0

    class Slow(FakeApp):
        def source(self) -> str:
            nonlocal reads
            reads += 1
            clock.now += 1.0  # each screen read takes a second
            return super().source()

    slow = AndroidDriver(Slow(), timeout_s=3, sleep=clock.sleep, clock=clock)
    with pytest.raises(StepFailed, match="could not find"):
        do(slow, 'tap "Pay now"')
    assert clock.now <= 3 + 1 + 0.25 and reads <= 4


def test_a_key_is_pressed_only_when_the_field_has_focus(
    app: FakeApp, driver: AndroidDriver
) -> None:
    do(driver, 'press "Enter" in "Email"')
    assert app.keys == [KEYS["enter"]]

    class Unfocusable(FakeApp):
        def attribute(self, element: str, name: str) -> str | None:
            return "false" if name == "focused" else super().attribute(element, name)

    other = Unfocusable()
    clock = Clock()
    stuck = AndroidDriver(other, timeout_s=0.5, sleep=clock.sleep, clock=clock)
    with pytest.raises(StepFailed, match="did not take focus"):
        do(stuck, 'press "Enter" in "Email"')
    assert other.keys == []


def test_a_secret_split_over_several_boxes_withholds_the_screenshot(
    app: FakeApp, driver: AndroidDriver, tmp_path: Path
) -> None:
    app.digits = "4821"
    assert not driver.screenshot(tmp_path / "otp.png", frozenset({"4821"}))
    assert driver.screenshot(tmp_path / "ok.png", frozenset({"9999"}))


def test_a_secret_that_appears_during_the_capture_withholds_it(
    app: FakeApp, driver: AndroidDriver, tmp_path: Path
) -> None:
    app.values["password"] = "s3cret!"
    real = app.screenshot_png

    def capture() -> bytes:
        app.echo_password = True  # the app shows it while the picture is taken
        return real()

    app.screenshot_png = capture  # type: ignore[method-assign]
    assert not driver.screenshot(tmp_path / "late.png", frozenset({"s3cret!"}))
    assert not (tmp_path / "late.png").exists()


def test_a_hidden_field_after_a_label_is_skipped() -> None:
    xml = render(
        [
            text("Email"),
            E("android.widget.EditText", {"resource-id": "x:id/ghost", "displayed": "false"}),
            E("android.widget.EditText", {"resource-id": "x:id/email"}),
        ]
    )
    found = find(parse_source(xml), "Email", FIELD)
    assert found is not None and found[0].id_name == "email"


def test_suggestions_keep_exact_values_and_read_back(app: FakeApp) -> None:
    xml = render(
        [
            E("android.widget.ImageButton", {"content-desc": "Pay  now", "clickable": "true"}),
            E("android.widget.ImageButton", {"content-desc": "Pay now", "clickable": "true"}),
        ]
    )
    screen = parse_source(xml)
    first = next(n for n in screen.nodes if n.desc == "Pay  now")
    line = suggest(screen, first)
    assert line == 'tap "desc=Pay  now"'
    parsed = parse_scenario(line).steps[0]
    found = find(screen, parsed.target or "", CLICK)
    assert found is not None and found[0].order == first.order


def test_a_failed_fill_into_a_password_field_still_counts_as_secret(tmp_path: Path) -> None:
    class Flaky(FakeApp):
        def type_text(self, element: str, value: str) -> None:
            super().type_text(element, value)
            self.echo_password = True
            raise RuntimeError("socket closed")  # the value arrived, the answer did not

    app = Flaky()
    clock = Clock()
    driver = AndroidDriver(app, timeout_s=0.5, sleep=clock.sleep, clock=clock)
    scenario = parse_scenario('type "hunter2" into "id=password"\n')
    result = run_scenario(scenario, driver, tmp_path)
    step_result = result.steps[0]
    assert step_result.status is Status.FAILED
    assert step_result.screenshot is None and "withheld" in (step_result.note or "")
    assert "hunter2" not in str(result.to_dict())


def test_a_hidden_checkbox_beside_a_label_is_ignored() -> None:
    xml = render(
        [
            E(
                "android.widget.LinearLayout",
                {},
                [
                    E("android.widget.CheckBox", {"checkable": "true", "displayed": "false"}),
                    E("android.widget.CheckBox", {"checkable": "true", "resource-id": "x:id/ok"}),
                    text("Remember me"),
                ],
            )
        ]
    )
    screen = parse_source(xml)
    label = next(n for n in screen.nodes if n.text == "Remember me")
    box = screen.checkable_for(label)
    assert box is not None and box.id_name == "ok"


def test_a_pinned_target_must_still_be_a_field_to_type_into(
    app: FakeApp, driver: AndroidDriver
) -> None:
    with pytest.raises(StepFailed, match="could not find"):
        driver.perform(Step(Action.FILL, "id=remember", "x"), "x")
    assert app.clicks == []
