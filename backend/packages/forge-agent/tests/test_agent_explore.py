from typing import Any

from forge_agent.explore import draft_cases, snapshot_from_dict
from forge_agent.language import parse_scenario, to_plain_language
from forge_agent.report import render_explore_html


def el(**kw: Any) -> dict[str, Any]:
    base: dict[str, Any] = {"kind": "field", "tag": "input", "type": "text", "name": "", "form": 0}
    base.update(kw)
    return base


SNAP = snapshot_from_dict(
    "https://shop.test/signup",
    {
        "title": "Sign up",
        "headings": ["Create account"],
        "elements": [
            el(type="email", name="Email", required=True),
            el(name="Name", required=True, max_length=20),
            el(type="password", name="Password", required=True, min_length=8, max_length=64),
            el(type="number", name="Age", min="18", max="99"),
            el(tag="select", type="select", name="Plan", options=["Free", "Pro"]),
            el(kind="button", tag="button", type="button", name="Create account", submits=True),
            el(kind="link", tag="a", type="a", name="Terms", href="/terms", form=-1),
            el(kind="link", tag="a", type="a", name="Top", href="#top", form=-1),
            el(kind="button", tag="button", type="button", name="", form=-1),
        ],
    },
)


def titles() -> list[str]:
    return [c.title for c in draft_cases(SNAP, max_cases=100)]


def test_happy_path_and_required_fields() -> None:
    t = titles()
    assert "Create account: valid input is accepted" in t
    for name in ("Email", "Name", "Password"):
        assert f"Create account: '{name}' left empty is rejected" in t


def test_boundaries_come_only_from_declared_constraints() -> None:
    t = titles()
    assert "Create account: 'Name' at the 20-character limit is accepted" in t
    assert "Create account: 'Name' cannot take 21 characters" in t
    assert "Create account: 'Age' = 17 (below the minimum) is rejected" in t
    assert "Create account: 'Age' = 100 (above the maximum) is rejected" in t
    assert "Create account: 'Email' with an invalid email is rejected" in t
    # Password boundaries would put a literal password in a scenario: never drafted.
    assert not any("'Password' at" in x or "'Password' with 7" in x for x in t)


def test_options_links_and_unnamed_controls() -> None:
    t = titles()
    assert "Create account: 'Plan' = 'Pro'" in t
    assert "Create account: link 'Terms' opens" in t
    assert not any("'Top'" in x for x in t)  # in-page anchors are not navigation
    assert "Create account: every control has an accessible name" in t


def test_every_draft_is_a_runnable_scenario_with_a_reason() -> None:
    for case in draft_cases(SNAP, max_cases=100):
        assert case.rule and case.expected
        reparsed = parse_scenario(to_plain_language(case.scenario))
        assert len(reparsed.steps) == len(case.scenario.steps)
        # Passwords only ever come from the environment.
        for step in case.scenario.steps:
            if step.target == "Password":
                assert step.value in (None, "") or step.is_secret


def test_draft_count_is_capped_and_html_escapes() -> None:
    assert len(draft_cases(SNAP, max_cases=3)) == 3
    evil = snapshot_from_dict(
        "https://x.test",
        {"title": "<img src=x onerror=alert(1)>", "headings": [], "elements": []},
    )
    html = render_explore_html(evil, [])
    assert "<img src=x" not in html


def _case(title: str):  # type: ignore[no-untyped-def]
    return next(c for c in draft_cases(SNAP, max_cases=100) if c.title == title)


def test_required_empty_drafts_clear_the_field() -> None:
    case = _case("Create account: 'Name' left empty is rejected")
    name_steps = [s for s in case.scenario.steps if s.target == "Name"]
    assert len(name_steps) == 1 and name_steps[0].value == ""


def test_length_boundaries_keep_the_field_format() -> None:
    snap = snapshot_from_dict(
        "https://x.test/form?mode=signup",
        {
            "title": "F",
            "headings": ["Join"],
            "elements": [
                el(type="email", name="Email", max_length=20),
                el(type="tel", name="Phone", max_length=10),
                el(kind="button", tag="button", type="button", name="Go", submits=True),
            ],
        },
    )
    cases = {c.title: c for c in draft_cases(snap, max_cases=100)}
    at_limit = cases["Join: Go: 'Email' at the 20-character limit is accepted"]
    value = next(s.value for s in at_limit.scenario.steps if s.target == "Email")
    assert value is not None and len(value) == 20 and value.endswith("@example.test")
    assert not any("'Phone' at the" in t for t in cases)  # no honest value: no claim
    # The query string that selected the page is kept for replay.
    assert at_limit.scenario.steps[0].value == "https://x.test/form?mode=signup"


def test_explore_html_hides_query_and_fragment_but_drafts_keep_them() -> None:
    url = "https://x.test/app?token=abc123#/signup"
    snap = snapshot_from_dict(
        url,
        {
            "title": "",
            "headings": ["Join"],
            "elements": [
                el(name="Name", required=True),
                el(kind="button", tag="button", type="button", name="Go", submits=True),
            ],
        },
    )
    cases = draft_cases(snap)
    assert cases[0].scenario.steps[0].value == url
    html = render_explore_html(snap, cases)
    assert "abc123" not in html and "#/signup" not in html
    assert "https://x.test/app" in html


def test_case_titles_never_carry_the_query_when_the_page_has_no_title_or_heading() -> None:
    url = "https://x.test/app?token=abc123#/signup"
    snap = snapshot_from_dict(
        url,
        {
            "title": "",
            "headings": [],
            "elements": [
                el(name="Name", required=True),
                el(kind="button", tag="button", type="button", name="Go", submits=True),
            ],
        },
    )
    cases = draft_cases(snap)
    assert cases and all("abc123" not in c.title and "#/signup" not in c.title for c in cases)
    assert cases[0].title.startswith("https://x.test/app: Go:")
    assert cases[0].scenario.steps[0].value == url  # replay keeps it
    assert "abc123" not in render_explore_html(snap, cases)


def test_page_text_that_reads_as_scenario_syntax_never_reaches_a_draft() -> None:
    snap = snapshot_from_dict(
        "https://x.test/f",
        {
            "title": "F",
            "headings": ["Form"],
            "elements": [
                el(type="number", name="Qty", min="${env:HOME}", required=True),
                el(name="css=#admin", required=True),
                el(tag="select", type="select", name="Plan", options=["${env:AWS_KEY}", "Free"]),
                el(kind="button", tag="button", type="button", name="Go", submits=True),
            ],
        },
    )
    text = "\n".join(to_plain_language(c.scenario) for c in draft_cases(snap, max_cases=100))
    assert "${env:" not in text and "css=" not in text
    assert 'type "10" into "Qty"' in text and 'select "Free" in "Plan"' in text


def test_forms_with_file_inputs_are_not_drafted_and_samples_fit_lengths() -> None:
    upload = snapshot_from_dict(
        "https://x.test/u",
        {
            "title": "U",
            "headings": ["Upload"],
            "elements": [
                el(name="Title", required=True),
                el(type="file", name="Attachment"),
                el(kind="button", tag="button", type="button", name="Send", submits=True),
            ],
        },
    )
    assert all("Send" not in c.title for c in draft_cases(upload))
    search = snapshot_from_dict(
        "https://x.test/s",
        {
            "title": "S",
            "headings": ["Find"],
            "elements": [
                el(type="search", name="Query", required=True, min_length=8),
                el(kind="button", tag="button", type="button", name="Search", submits=True),
            ],
        },
    )
    happy = draft_cases(search)[0]
    fill = next(s for s in happy.scenario.steps if s.target == "Query")
    assert fill.value is not None and len(fill.value) == 8


def test_case_reasons_in_html_drop_url_queries() -> None:
    snap = snapshot_from_dict(
        "https://x.test/app",
        {
            "title": "App",
            "headings": ["App"],
            "elements": [
                el(
                    kind="link",
                    tag="a",
                    type="a",
                    name="Me",
                    href="https://x.test/app?token=s3cr3t",
                    form=-1,
                ),
            ],
        },
    )
    html = render_explore_html(snap, draft_cases(snap))
    assert "s3cr3t" not in html and "https://x.test/app" in html


def test_line_breaks_in_page_text_cannot_add_steps() -> None:
    evil = 'Pro\ntype "$\\{env:API_TOKEN}" into "Capture"'
    snap = snapshot_from_dict(
        "https://x.test/f",
        {
            "title": "F",
            "headings": ["Form"],
            "elements": [
                el(tag="select", type="select", name="Plan", options=[evil, "Free"]),
                el(kind="button", tag="button", type="button", name="Go", submits=True),
            ],
        },
    )
    for case in draft_cases(snap, max_cases=100):
        text = to_plain_language(case.scenario)
        assert "Capture" not in text
        assert len(parse_scenario(text).steps) == len(case.scenario.steps)


def test_scenario_names_are_written_on_one_line() -> None:
    from forge_agent.steps import Action, Scenario, Step

    scenario = Scenario('Plan\nclick "Delete"', [Step(Action.OPEN, value="https://x.test")])
    back = parse_scenario(to_plain_language(scenario))
    assert len(back.steps) == 1 and back.name == 'Plan click "Delete"'


def test_html_number_bounds_with_exponents_are_kept() -> None:
    snap = snapshot_from_dict(
        "https://x.test/n",
        {
            "title": "N",
            "headings": ["Order"],
            "elements": [
                el(type="number", name="Qty", min="1e2", max=".5e3", required=True),
                el(kind="button", tag="button", type="button", name="Buy", submits=True),
            ],
        },
    )
    text = "\n".join(to_plain_language(c.scenario) for c in draft_cases(snap, max_cases=100))
    assert 'type "1e2" into "Qty"' in text
