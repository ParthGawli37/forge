"""Real browser tests against loopback pages (no internet)."""

from pathlib import Path

import pytest

from forge_agent.browser import BrowserDriver
from forge_agent.explore import draft_cases, snapshot_page
from forge_agent.language import load_scenario, parse_scenario
from forge_agent.runner import Status, run_scenario

EXAMPLES = Path(__file__).parents[1] / "examples" / "society-billing"

pytestmark = pytest.mark.browser

ENV = {"DEMO_ADMIN_PASSWORD": "admin-pass", "DEMO_OWNER_PASSWORD": "owner-pass"}


def _driver(browser: str) -> BrowserDriver:
    return BrowserDriver(browser, headless=True, timeout_ms=3000)  # type: ignore[arg-type]


@pytest.mark.parametrize("name", ["admin-reconciliation", "owner-bills", "wrong-password"])
def test_demo_scenarios_pass_in_a_real_browser(
    browser_available: str, site_url: str, tmp_path: Path, name: str
) -> None:
    scenario = load_scenario(EXAMPLES / f"{name}.forge")
    demo = f"{site_url}/examples/society-billing/index.html"
    scenario.steps = [
        s
        if s.value != "http://127.0.0.1:8765/index.html"
        else type(s)(s.action, None, demo, s.line)
        for s in scenario.steps
    ]
    driver = _driver(browser_available)
    try:
        result = run_scenario(scenario, driver, tmp_path, env=ENV)
    finally:
        driver.close()
    failures = [(s.description, s.error) for s in result.steps if s.status != Status.PASSED]
    assert result.status is Status.PASSED, failures
    assert all(s.screenshot for s in result.steps)
    assert all((tmp_path / str(s.screenshot)).stat().st_size > 1000 for s in result.steps)


def test_a_wrong_expectation_fails_with_evidence(
    browser_available: str, site_url: str, tmp_path: Path
) -> None:
    scenario = parse_scenario(
        f'open {site_url}/tests/site/tricky.html\nexpect text "Invoices"\nclick "Load more"\n'
    )
    driver = _driver(browser_available)
    try:
        result = run_scenario(scenario, driver, tmp_path)
    finally:
        driver.close()
    assert [s.status for s in result.steps] == [Status.PASSED, Status.FAILED, Status.SKIPPED]
    assert "never appeared" in (result.steps[1].error or "")
    assert any("demo console error" in e for e in result.evidence.console_errors)
    assert any("missing-endpoint: HTTP 404" in r for r in result.evidence.failed_requests)


def test_ambiguous_targets_are_refused_not_guessed(
    browser_available: str, site_url: str, tmp_path: Path
) -> None:
    scenario = parse_scenario(
        f"open {site_url}/tests/site/tricky.html\n"
        'click "testid=delete-2"\n'
        'expect text "deleted 2 by id"\n'
        'click "Load more"\n'
        'expect text "Late content"\n'
        'type "router" into "Search"\n'
        'click "Delete"\n'
    )
    driver = _driver(browser_available)
    try:
        result = run_scenario(scenario, driver, tmp_path)
        out = driver.page.locator("#out").inner_text()
    finally:
        driver.close()
    statuses = [s.status for s in result.steps]
    assert statuses == [Status.PASSED] * 6 + [Status.FAILED], [s.error for s in result.steps]
    assert "matches 2 visible elements" in (result.steps[6].error or "")
    assert out == "deleted 2 by id"  # nothing was clicked by the refused step
    assert result.steps[1].found_by == "testid="
    assert result.steps[5].found_by == "label"


def test_explore_reads_the_demo_login_form(browser_available: str, site_url: str) -> None:
    driver = _driver(browser_available)
    try:
        driver.page.goto(f"{site_url}/examples/society-billing/index.html?wing=A#/login")
        snap = snapshot_page(driver.page)
    finally:
        driver.close()
    assert snap.url.endswith("index.html?wing=A#/login")  # kept for replay
    names = {(e.kind, e.name) for e in snap.elements}
    assert {("field", "Email"), ("field", "Password"), ("button", "Sign in")} <= names
    titles = [c.title for c in draft_cases(snap)]
    assert "Sign in: valid input is accepted" in titles
    assert "Sign in: 'Email' with an invalid email is rejected" in titles


def test_file_urls_are_refused_by_the_driver_too(browser_available: str) -> None:
    from forge_agent.driver import StepFailed
    from forge_agent.steps import Action, ScenarioError, Step

    driver = _driver(browser_available)
    try:
        with pytest.raises((StepFailed, ScenarioError)):
            driver.perform(Step(Action.OPEN, value="file:///etc/passwd"), "file:///etc/passwd")
    finally:
        driver.close()


def test_pinned_targets_wait_for_late_elements(
    browser_available: str, site_url: str, tmp_path: Path
) -> None:
    scenario = parse_scenario(
        f"open {site_url}/tests/site/tricky.html\n"
        'click "Load more"\n'
        'expect "css=#late" to be visible\n'
    )
    driver = _driver(browser_available)
    try:
        result = run_scenario(scenario, driver, tmp_path)
    finally:
        driver.close()
    assert result.status is Status.PASSED, [s.error for s in result.steps]


def test_values_typed_into_password_fields_are_masked_whatever_the_target(
    browser_available: str, site_url: str, tmp_path: Path
) -> None:
    """A pinned target gives no hint that the field is a password; the driver checks the field
    itself, and the page echoing the value into the console is scrubbed too."""
    scenario = parse_scenario(
        f"open {site_url}/tests/site/tricky.html\n"
        'type "hunter2-literal" into "css=#pin"\n'
        'type "${env:API_TOKEN}" into "Search"\n'
        'click "Echo"\n'
    )
    driver = _driver(browser_available)
    try:
        result = run_scenario(scenario, driver, tmp_path, env={"API_TOKEN": "tok-123456"})
    finally:
        driver.close()
    assert result.status is Status.PASSED, [s.error for s in result.steps]
    assert "hunter2-literal" not in result.steps[1].description
    dumped = str(result.to_dict())
    assert "hunter2-literal" not in dumped and "tok-123456" not in dumped
    assert any("echo:" in e for e in result.evidence.console_errors)


def test_snapshot_names_follow_aria_not_html_name(browser_available: str, site_url: str) -> None:
    driver = _driver(browser_available)
    try:
        driver.page.goto(f"{site_url}/tests/site/names.html")
        snap = snapshot_page(driver.page)
    finally:
        driver.close()
    names = [e.name for e in snap.elements if e.kind == "field"]
    assert names == ["Flat number", "", "Plan"]
    assert any(e.kind == "button" and e.name == "Save draft" for e in snap.elements)
    plan = next(e for e in snap.elements if e.name == "Plan")
    assert plan.options == ["Professional", "Free"]  # the label select_option(label=) matches


def test_secrets_the_page_shows_elsewhere_are_masked_in_screenshots(
    browser_available: str, site_url: str, tmp_path: Path
) -> None:
    scenario = parse_scenario(
        f"open {site_url}/tests/site/tricky.html\n"
        'type "${env:API_TOKEN}" into "Search"\n'
        'click "Show"\n'
        'expect text "Your token is"\n'
    )
    driver = _driver(browser_available)
    try:
        result = run_scenario(scenario, driver, tmp_path, env={"API_TOKEN": "tok-123456"})
        masks = driver.secret_masks(frozenset({"tok-123456"}))
        masked_ids = {m.evaluate("(e) => e.id") for m in masks}
    finally:
        driver.close()
    assert result.status is Status.PASSED, [s.error for s in result.steps]
    assert all(s.screenshot for s in result.steps)
    # Both the field it was typed into and the paragraph that echoes it are blanked.
    assert masked_ids == {"q", "shown"}


def test_an_unrecognised_alias_to_a_password_field_is_masked_on_every_path(
    browser_available: str, site_url: str, tmp_path: Path
) -> None:
    from forge_agent.cli import main

    text = (
        f"open {site_url}/tests/site/tricky.html\n"
        'type "hunter2-literal" into "css=#pw"\n'  # passes: the driver sees type=password
        'type "y" into "css=#missing"\n'  # fails
        'type "hunter2-literal" into "css=#pw"\n'  # skipped
    )
    driver = _driver(browser_available)
    try:
        result = run_scenario(parse_scenario(text), driver, tmp_path)
    finally:
        driver.close()
    assert [s.status for s in result.steps] == [
        Status.PASSED,
        Status.PASSED,
        Status.FAILED,
        Status.SKIPPED,
    ]
    assert "hunter2-literal" not in str(result.to_dict())
    path = tmp_path / "s.forge"
    path.write_text(text)
    import contextlib
    import io

    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        assert main(["check", str(path)]) == 0
    assert "hunter2-literal" not in out.getvalue()


def test_a_secret_copied_into_a_placeholder_is_masked(
    browser_available: str, site_url: str, tmp_path: Path
) -> None:
    scenario = parse_scenario(
        f"open {site_url}/tests/site/tricky.html\n"
        'type "${env:API_TOKEN}" into "Search"\n'
        'click "Hint"\n'
    )
    driver = _driver(browser_available)
    try:
        result = run_scenario(scenario, driver, tmp_path, env={"API_TOKEN": "tok-654321"})
        masked_ids = {
            m.evaluate("(e) => e.id") for m in driver.secret_masks(frozenset({"tok-654321"}))
        }
    finally:
        driver.close()
    assert result.status is Status.PASSED, [s.error for s in result.steps]
    assert masked_ids == {"q", "hint"}


def test_scroll_and_swipe_work_in_the_browser_and_launch_is_refused(
    browser_available: str, site_url: str, tmp_path: Path
) -> None:
    driver = _driver(browser_available)
    try:
        page = driver.page
        page.goto(f"{site_url}/tests/site/long.html")
        assert page.evaluate("window.scrollY") == 0
        button = page.get_by_role("button", name="Download archive")
        result = run_scenario(parse_scenario('scroll to "Download archive"\n'), driver, tmp_path)
        assert result.status is Status.PASSED and result.steps[0].found_by == "button named"
        box = button.bounding_box()
        viewport = page.viewport_size
        assert box is not None and viewport is not None
        assert 0 <= box["y"] < viewport["height"]  # brought into view
        before = page.evaluate("window.scrollY")
        run_scenario(parse_scenario("swipe up\n"), driver, tmp_path)
        page.wait_for_function(f"window.scrollY > {before}")  # the content moved up
        launch = run_scenario(parse_scenario('launch app "com.demo"\n'), driver, tmp_path)
    finally:
        driver.close()
    assert launch.steps[0].status is Status.FAILED
    assert "--android" in (launch.steps[0].error or "")
