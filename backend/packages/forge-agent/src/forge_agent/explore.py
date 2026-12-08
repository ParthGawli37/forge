"""Explore a page and draft test cases from what is on it.

The snapshot reads the page's interactive elements (fields, buttons, links) with their
accessible names and validation attributes. Drafting is deterministic: fixed test-design rules
(happy path, required fields, formats, boundary values on lengths and numbers, every option,
links) turn the snapshot into draft cases, each with the rule that produced it. Nothing is
invented: a rule fires only when the page itself declares the constraint.

Drafts are proposals. A person reviews them before they become test cases (as with every
FORGE draft).

Password-like fields are recorded by name only. Their values are never read.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field, replace
from importlib.resources import files
from typing import TYPE_CHECKING, Any

from forge_agent.steps import Action, Scenario, Step

if TYPE_CHECKING:
    from playwright.sync_api import Page

# Runs in the page. Reads names the way assistive technology would: label, aria-label,
# placeholder, then text. Never reads values of password fields (or any value at all).
_SNAPSHOT_JS = (files("forge_agent") / "snapshot.js").read_text(encoding="utf-8")


@dataclass(slots=True)
class Element:
    kind: str  # field, button, link
    tag: str
    type: str
    name: str
    required: bool = False
    min_length: int | None = None
    max_length: int | None = None
    min: str | None = None
    max: str | None = None
    pattern: str | None = None
    options: list[str] = field(default_factory=list)
    href: str | None = None
    form: int = -1
    submits: bool = False

    @property
    def is_sensitive(self) -> bool:
        return self.type == "password"


@dataclass(slots=True)
class PageSnapshot:
    url: str
    title: str
    headings: list[str]
    elements: list[Element]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class DraftCase:
    title: str
    technique: str
    rule: str
    priority: str  # high, medium, low
    scenario: Scenario
    expected: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "title": self.title,
            "technique": self.technique,
            "rule": self.rule,
            "priority": self.priority,
            "expected": self.expected,
            "scenario": self.scenario.to_dict(),
        }


def snapshot_page(page: Page) -> PageSnapshot:
    raw: dict[str, Any] = page.evaluate(_SNAPSHOT_JS)
    # Keep the full address: a query string or a #/route can select the page the drafts were
    # made from. The HTML report shows it without query and fragment.
    return snapshot_from_dict(page.url, raw)


def snapshot_from_dict(url: str, raw: dict[str, Any]) -> PageSnapshot:
    fields = set(Element.__dataclass_fields__)
    elements = [Element(**{k: v for k, v in e.items() if k in fields}) for e in raw["elements"]]
    return PageSnapshot(url, str(raw.get("title", "")), list(raw.get("headings", [])), elements)


# ---- drafting ---------------------------------------------------------------------------------

_SAMPLE_BY_TYPE = {
    "email": "qa.tester@example.test",
    "tel": "9876543210",
    "number": "10",
    "url": "https://example.test",
    "date": "2026-12-08",
    "password": "${env:FORGE_TEST_PASSWORD}",
    "search": "test",
}


_CONTROL = re.compile(r"[\x00-\x1f\x7f\x85\u2028\u2029]")
_NUMBER = re.compile(r"-?(\d+(\.\d+)?|\.\d+)([eE][-+]?\d+)?")  # HTML floating-point number
_LENGTH_FITTED = frozenset({"email", "tel", "search"})
# Controls a fill step cannot drive; a form with one is not drafted (uploads are not supported).
_UNFILLABLE = frozenset({"file"})


def _sample(el: Element) -> str:
    if el.type == "number":
        if el.min is not None:
            return el.min
        if el.max is not None:
            return el.max
    if el.type in _SAMPLE_BY_TYPE:
        sample = _SAMPLE_BY_TYPE[el.type]
        return _fit_length(el, sample) if el.type in _LENGTH_FITTED else sample
    base = "Test " + (el.name or "value")
    if el.max_length is not None:
        base = base[: el.max_length]
    if el.min_length is not None and len(base) < el.min_length:
        base = base + "x" * (el.min_length - len(base))
    return base


def _fit_length(el: Element, value: str) -> str:
    """The sample made to respect the field's declared minlength and maxlength."""
    n = len(value)
    if el.max_length is not None and n > el.max_length:
        target = el.max_length
    elif el.min_length is not None and n < el.min_length:
        target = el.min_length
    else:
        return value
    if el.type == "tel":
        return "9" * target
    fitted = _value_of_length(el, target)
    return fitted if fitted is not None else value


def _page_text_safe(text: str) -> bool:
    """Page text that becomes a step target or value must not read as scenario syntax: a
    ``${env:NAME}`` value would make replay type a local secret into the page, and a
    ``css=``/``testid=``-style name would aim the step at an element the page chose."""
    if "${env:" in text or _CONTROL.search(text):
        return False  # a line break would let page text add its own steps to a draft
    prefix, sep, rest = text.partition("=")
    return not (
        sep and rest and prefix.strip() in ("css", "testid", "label", "placeholder", "text")
    )


def _sanitise(el: Element) -> Element | None:
    """Drop what the page supplied that could turn into scenario syntax (see above)."""
    if el.name and not _page_text_safe(el.name):
        return None
    el.options = [o for o in el.options if _page_text_safe(o)]
    for bound in ("min", "max"):
        value = getattr(el, bound)
        if value is not None and not _NUMBER.fullmatch(value):
            setattr(el, bound, None)
    return el


def _fill_steps(fields: list[Element], override: dict[int, str | None]) -> list[Step]:
    steps: list[Step] = []
    for i, el in enumerate(fields):
        value = override.get(i, _sample(el))
        if value is None:
            continue
        if el.tag == "select":
            if el.options:
                steps.append(
                    Step(Action.SELECT, el.name, value if i in override else el.options[-1])
                )
        elif el.type in ("checkbox", "radio"):
            steps.append(Step(Action.CHECK, el.name))
        else:
            steps.append(Step(Action.FILL, el.name, value))
    return steps


def draft_cases(snap: PageSnapshot, *, max_cases: int = 30) -> list[DraftCase]:
    cases: list[DraftCase] = []
    kept = [_sanitise(replace(e, options=list(e.options))) for e in snap.elements]
    snap = replace(snap, elements=[e for e in kept if e is not None])
    open_step = Step(Action.OPEN, value=snap.url)
    short_url = snap.url.split("?", 1)[0].split("#", 1)[0]  # titles never carry a query
    page_name = snap.headings[0] if snap.headings else (snap.title or short_url)

    forms: dict[int, list[Element]] = {}
    for el in snap.elements:
        if el.form >= 0:
            forms.setdefault(el.form, []).append(el)

    for form_index, members in sorted(forms.items()):
        fields = [e for e in members if e.kind == "field" and e.name]
        submit = next((e for e in members if e.submits and e.name), None)
        if not fields or submit is None or any(e.type in _UNFILLABLE for e in members):
            continue
        same = submit.name.casefold() == page_name.casefold()
        label = page_name if same else f"{page_name}: {submit.name}"

        def case(
            title: str,
            technique: str,
            rule: str,
            priority: str,
            override: dict[int, str | None],
            expected: str,
            *,
            _fields: list[Element] = fields,
            _submit: Element = submit,
            _label: str = label,
        ) -> DraftCase:
            steps = [open_step, *_fill_steps(_fields, override), Step(Action.CLICK, _submit.name)]
            return DraftCase(
                f"{_label}: {title}",
                technique,
                rule,
                priority,
                Scenario(f"{_label}: {title}", steps),
                expected,
            )

        cases.append(
            case(
                "valid input is accepted",
                "Happy path",
                f"form {form_index + 1} has {len(fields)} fields and a '{submit.name}' button",
                "high",
                {},
                "The form is accepted and the next screen or a success message appears.",
            )
        )
        for i, el in enumerate(fields):
            if el.required and el.tag != "select" and el.type not in ("checkbox", "radio"):
                cases.append(
                    case(
                        f"'{el.name}' left empty is rejected",
                        "Negative: required field",
                        f"'{el.name}' is marked required",
                        "high",
                        {i: ""},  # typing nothing also clears a prefilled value
                        f"The form is not submitted and '{el.name}' shows it is required.",
                    )
                )
            if el.type == "email":
                cases.append(
                    case(
                        f"'{el.name}' with an invalid email is rejected",
                        "Equivalence partition: invalid format",
                        f"'{el.name}' is an email field",
                        "medium",
                        {i: "not-an-email"},
                        f"The form is not submitted and '{el.name}' explains the expected format.",
                    )
                )
            at_limit = _value_of_length(el, el.max_length) if el.max_length else None
            if el.max_length is not None and at_limit is not None:
                n = el.max_length
                cases.append(
                    case(
                        f"'{el.name}' at the {n}-character limit is accepted",
                        "Boundary value analysis",
                        f"'{el.name}' has maxlength={n}",
                        "medium",
                        {i: at_limit},
                        f"All {n} characters are kept and the form is accepted.",
                    )
                )
                cases.append(
                    case(
                        f"'{el.name}' cannot take {n + 1} characters",
                        "Boundary value analysis",
                        f"'{el.name}' has maxlength={n}",
                        "medium",
                        {i: at_limit + "a"},
                        f"The field stops at {n} characters (or the form rejects the value).",
                    )
                )
            if (
                el.min_length is not None
                and el.min_length > 1
                and _value_of_length(el, el.min_length - 1) is not None
            ):
                n = el.min_length
                cases.append(
                    case(
                        f"'{el.name}' with {n - 1} characters is rejected",
                        "Boundary value analysis",
                        f"'{el.name}' has minlength={n}",
                        "medium",
                        {i: _value_of_length(el, n - 1)},
                        f"The form is not submitted; '{el.name}' needs at least {n} characters.",
                    )
                )
            if el.type == "number":
                for bound, word, delta in (
                    (el.min, "below the minimum", -1),
                    (el.max, "above the maximum", 1),
                ):
                    if bound is None:
                        continue
                    try:
                        outside = _fmt(float(bound) + delta)
                    except ValueError:
                        continue
                    cases.append(
                        case(
                            f"'{el.name}' = {bound} is accepted",
                            "Boundary value analysis",
                            f"'{el.name}' has {'min' if delta < 0 else 'max'}={bound}",
                            "medium",
                            {i: bound},
                            f"{bound} is accepted.",
                        )
                    )
                    cases.append(
                        case(
                            f"'{el.name}' = {outside} ({word}) is rejected",
                            "Boundary value analysis",
                            f"'{el.name}' has {'min' if delta < 0 else 'max'}={bound}",
                            "high",
                            {i: outside},
                            f"The form is not submitted and '{el.name}' shows the allowed range.",
                        )
                    )
            if el.tag == "select" and len(el.options) > 1:
                for option in el.options[:6]:
                    cases.append(
                        case(
                            f"'{el.name}' = '{option}'",
                            "Equivalence partition: each option",
                            f"'{el.name}' offers {len(el.options)} options",
                            "low",
                            {i: option},
                            f"'{option}' is accepted and the result reflects it.",
                        )
                    )

    for el in snap.elements:
        if (
            el.kind == "link"
            and el.name
            and el.href
            and not el.href.startswith(("#", "javascript:", "mailto:"))
        ):
            steps = [
                open_step,
                Step(Action.CLICK, el.name),
                Step(Action.EXPECT_NO_TEXT, value="404"),
            ]
            cases.append(
                DraftCase(
                    f"{page_name}: link '{el.name}' opens",
                    "Navigation",
                    f"the page links to {el.href}",
                    "low",
                    Scenario(f"{page_name}: link '{el.name}' opens", steps),
                    "The linked page opens without an error.",
                )
            )

    unnamed = [e for e in snap.elements if not e.name and e.kind in ("field", "button")]
    if unnamed:
        cases.append(
            DraftCase(
                f"{page_name}: every control has an accessible name",
                "Accessibility check",
                f"{len(unnamed)} control(s) have no label, aria-label or text",
                "medium",
                Scenario(
                    f"{page_name}: accessible names",
                    [open_step, Step(Action.SCREENSHOT, value="unnamed controls")],
                ),
                "Each field and button has a visible label or an aria-label a screen reader "
                "can announce.",
            )
        )
    return cases[:max_cases]


_EMAIL_DOMAIN = "@example.test"


def _value_of_length(el: Element, n: int) -> str | None:
    """A value of exactly ``n`` characters that is otherwise valid for the field, or ``None``
    when there is none (so no draft claims a length boundary it cannot test honestly).
    Passwords are never drafted: the value would sit in the scenario in plain text."""
    if el.is_sensitive or n < 0:
        return None
    if el.type == "email":
        local = n - len(_EMAIL_DOMAIN)
        return "a" * local + _EMAIL_DOMAIN if local >= 1 else None
    if el.tag == "textarea" or el.type in ("text", "search"):
        return "a" * n
    return None


def _fmt(n: float) -> str:
    return str(int(n)) if n.is_integer() else str(n)
