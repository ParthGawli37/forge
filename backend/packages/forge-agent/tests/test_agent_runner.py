import json
from pathlib import Path

from forge_agent.driver import Outcome, PageEvidence, StepFailed
from forge_agent.language import parse_scenario
from forge_agent.report import render_run_html, write_run_report
from forge_agent.runner import Status, run_scenario
from forge_agent.steps import MASK, Action, Step


class FakeDriver:
    """Records what it was asked to do; fails on a chosen step."""

    name = "fake"

    def __init__(self, fail_on: Action | None = None, crash_on: Action | None = None) -> None:
        self.fail_on = fail_on
        self.crash_on = crash_on
        self.typed: list[str | None] = []
        self.withhold = False
        self.seen_secrets: frozenset[str] = frozenset()
        self.closed = False

    def perform(self, step: Step, value: str | None) -> Outcome:
        if step.action is self.crash_on:
            raise RuntimeError(f"driver blew up while typing {value}")
        if step.action is self.fail_on:
            raise StepFailed(f"could not do it with {value}")
        self.typed.append(value)
        return Outcome(found_by="label" if step.target else None)

    def screenshot(self, path: Path, secrets: frozenset[str] = frozenset()) -> bool:
        self.seen_secrets = secrets
        if self.withhold:
            return False
        path.write_bytes(b"\x89PNG fake")
        return True

    def current_location(self) -> str:
        return "https://app.test/page"

    def evidence(self) -> PageEvidence:
        return PageEvidence(console_errors=["boom <script>", "x" * 495 + "s3cret-pw tail"])

    def close(self) -> None:
        self.closed = True


SCENARIO = parse_scenario(
    "scenario: Login\n"
    "open https://app.test\n"
    'type "${env:PW}" into "Password"\n'
    'click "Sign in"\n'
    'expect text "Welcome"\n'
)


def test_all_steps_pass_with_a_screenshot_each(tmp_path: Path) -> None:
    driver = FakeDriver()
    result = run_scenario(SCENARIO, driver, tmp_path, env={"PW": "s3cret-pw"})
    assert result.status is Status.PASSED
    assert result.counts == {"passed": 4, "failed": 0, "skipped": 0}
    assert driver.typed[1] == "s3cret-pw"  # the real value reaches the driver
    assert all(s.screenshot for s in result.steps)
    assert all((tmp_path / str(s.screenshot)).exists() for s in result.steps)
    assert result.steps[1].found_by == "label"


def test_first_failure_skips_the_rest(tmp_path: Path) -> None:
    seen: list[int] = []
    result = run_scenario(
        SCENARIO,
        FakeDriver(fail_on=Action.CLICK),
        tmp_path,
        env={"PW": "x"},
        on_step=lambda r: seen.append(r.index),
    )
    assert result.status is Status.FAILED
    assert [s.status for s in result.steps] == [
        Status.PASSED,
        Status.PASSED,
        Status.FAILED,
        Status.SKIPPED,
    ]
    assert result.steps[2].screenshot is not None  # evidence of the failure
    assert result.steps[3].screenshot is None
    assert seen == [1, 2, 3, 4]


def test_a_driver_crash_is_a_failed_step_and_secrets_are_redacted(tmp_path: Path) -> None:
    result = run_scenario(
        SCENARIO, FakeDriver(crash_on=Action.FILL), tmp_path, env={"PW": "s3cret-pw"}
    )
    step = result.steps[1]
    assert step.status is Status.FAILED
    assert step.error is not None and "s3cret-pw" not in step.error and MASK in step.error


def test_a_missing_secret_fails_the_step_not_the_agent(tmp_path: Path) -> None:
    result = run_scenario(SCENARIO, FakeDriver(), tmp_path, env={})
    assert result.steps[1].status is Status.FAILED
    assert "PW is not set" in (result.steps[1].error or "")


def test_reports_never_contain_secrets_and_escape_page_text(tmp_path: Path) -> None:
    result = run_scenario(SCENARIO, FakeDriver(), tmp_path, env={"PW": "s3cret-pw"})
    html_path = write_run_report(result, tmp_path)
    html = html_path.read_text()
    data = json.loads((tmp_path / "report.json").read_text())
    assert "s3cret-pw" not in html and "s3cret-pw" not in json.dumps(data)
    assert "<script>" not in html and "boom &lt;script&gt;" in html
    assert data["status"] == "passed" and data["counts"]["passed"] == 4
    assert "4 of 4 steps passed" in render_run_html(result)


def test_screenshots_get_the_secrets_and_can_be_withheld(tmp_path: Path) -> None:
    driver = FakeDriver()
    driver.withhold = True
    result = run_scenario(SCENARIO, driver, tmp_path, env={"PW": "s3cret-pw"})
    assert driver.seen_secrets == frozenset({"s3cret-pw"})
    assert all(s.screenshot is None for s in result.steps)
    assert "screenshot withheld" in (result.steps[-1].note or "")


def test_secrets_crossing_the_evidence_length_limit_are_scrubbed_first(tmp_path: Path) -> None:
    result = run_scenario(SCENARIO, FakeDriver(), tmp_path, env={"PW": "s3cret-pw"})
    long = result.evidence.console_errors[1]
    assert len(long) == 500 and "s3cr" not in long


def test_typed_values_are_revealed_only_after_the_driver_saw_a_normal_field(
    tmp_path: Path,
) -> None:
    scenario = parse_scenario(
        'open https://app.test\ntype "parth" into "css=#user"\n'
        'click "Go"\ntype "x1" into "css=#pw"\n'
    )
    result = run_scenario(scenario, FakeDriver(fail_on=Action.CLICK), tmp_path)
    assert "parth" in result.steps[1].description  # ran on a normal field
    assert "x1" not in result.steps[3].description  # skipped: never confirmed


def test_secrets_are_scrubbed_from_every_field_before_progress_is_reported(tmp_path: Path) -> None:
    class Echoing(FakeDriver):
        def current_location(self) -> str:  # the page puts what was typed into its address
            return "https://app.test/session/" + "".join(t or "" for t in self.typed[1:])

    scenario = parse_scenario(
        "open https://app.test/login?token=abc#frag\n"
        'type "hunter2" into "Password"\n'
        'type "hunter2" into "Search"\n'
    )
    seen: list[str] = []
    result = run_scenario(
        scenario,
        Echoing(),
        tmp_path,
        on_step=lambda r: seen.append(f"{r.description} {r.location} {r.error} {r.note}"),
    )
    assert result.status is Status.PASSED
    assert not any("hunter2" in line for line in seen)
    assert all("hunter2" not in f"{s.description}{s.location}" for s in result.steps)
    assert result.steps[0].description == "Open https://app.test/login"
    assert scenario.steps[0].value == "https://app.test/login?token=abc#frag"  # replay keeps it


def test_long_errors_are_shortened_only_after_secrets_are_removed(tmp_path: Path) -> None:
    secret = "token-ABCDEFGHIJKLMNOP"

    class Echoing(FakeDriver):
        def perform(self, step: Step, value: str | None) -> Outcome:
            if step.action is Action.CLICK:  # an error that echoes an earlier secret at the cut
                raise RuntimeError("x" * 480 + secret + " more")
            return super().perform(step, value)

    scenario = parse_scenario('type "${env:TOKEN}" into "Token"\nclick "Go"\n')
    result = run_scenario(scenario, Echoing(), tmp_path, env={"TOKEN": secret})
    error = result.steps[1].error or ""
    assert len(error) <= 500
    assert "token-ABC" not in error and secret[:5] not in error.replace("x", "")


def test_multiline_errors_keep_one_scrubbed_line(tmp_path: Path) -> None:
    secret = "line-one\nline-two"

    class Multi(FakeDriver):
        def perform(self, step: Step, value: str | None) -> Outcome:
            if step.action is Action.CLICK:
                raise StepFailed(f"echo: {secret} end")
            return super().perform(step, value)

    scenario = parse_scenario('type "${env:S}" into "Secret"\nclick "Go"\n')
    result = run_scenario(scenario, Multi(), tmp_path, env={"S": secret})
    assert result.steps[1].error == f"echo: {MASK} end"
