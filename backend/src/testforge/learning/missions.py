"""The missions: a scenario, a task, an answer shape, and a deterministic grader.

Graders never use a model. Each criterion says what was checked and how to improve, and points
to a knowledge base article, so a learner can see exactly why they got their score.
"""

import re
from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field, StringConstraints, ValidationError

from forge_core.errors import InvalidError
from testforge.learning.grading import Criterion, Grade, check, partial

Short = Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)]
Long = Annotated[str, StringConstraints(strip_whitespace=True, max_length=5000)]


@dataclass(frozen=True)
class Mission:
    id: str
    title: str
    skill: str
    level: Literal["beginner", "intermediate"]
    summary: str
    scenario: str
    task: str
    hints: tuple[str, ...]
    article: str  # knowledge base slug
    answer_model: type[BaseModel]
    grader: Callable[[Any], Grade]
    form: str  # which answer form the UI shows
    data: dict[str, Any]  # extra structured content for the form (rows to fill, options)

    def grade(self, answers: dict[str, Any]) -> Grade:
        try:
            parsed = self.answer_model.model_validate(answers)
        except ValidationError as exc:
            first = exc.errors()[0]
            where = ".".join(str(p) for p in first["loc"]) or "answer"
            raise InvalidError(f"Check your answer ({where}): {first['msg']}.") from None
        return self.grader(parsed)


# ---------- 1. boundary values ----------


class ValueCheck(BaseModel):
    value: Short
    accepted: bool


class BoundaryAnswer(BaseModel):
    values: list[ValueCheck] = Field(min_length=1, max_length=30)


def _number(text: str) -> Decimal | None:
    try:
        return Decimal(text.strip())
    except InvalidOperation:
        return None


def grade_boundaries(answer: BoundaryAnswer) -> Grade:
    low, high = Decimal(1), Decimal(10)
    numbers = {_number(v.value): v.accepted for v in answer.values if _number(v.value) is not None}
    edges = [low - 1, low, high, high + 1]
    found = [e for e in edges if e in numbers]
    wrong = [
        str(n)
        for n, accepted in numbers.items()
        if n is not None and accepted != (low <= n <= high and n == n.to_integral_value())
    ]
    inside = [n for n in (low + 1, high - 1) if n in numbers]
    return Grade(
        (
            partial(
                "Both edges and their neighbours",
                len(found),
                4,
                50,
                "You tested 0, 1, 10 and 11: the values where off-by-one bugs live."
                if len(found) == 4
                else "Missing: "
                + ", ".join(str(e) for e in edges if e not in numbers)
                + ". Test each boundary and the value just outside it.",
            ),
            check(
                "Expected results",
                not wrong,
                30,
                "Every expected result is right.",
                f"Check the expected result for: {', '.join(wrong)}. "
                "Only whole numbers 1 to 10 are accepted.",
            ),
            check(
                "Three-point boundaries",
                len(inside) == 2,
                10,
                "You also tested 2 and 9 (three-point analysis).",
                "Bonus: three-point analysis also tests 2 and 9, just inside the boundaries.",
            ),
            check(
                "Focused",
                len(answer.values) <= 10,
                10,
                "A small, focused set of values.",
                "Boundary analysis needs few values; "
                "more than 10 adds cost without new information.",
            ),
        )
    )


# ---------- 2. equivalence partitions ----------


class PartitionPick(BaseModel):
    value: Short
    expected: Literal["rejected_too_young", "accepted", "accepted_senior", "rejected_invalid"]


class PartitionAnswer(BaseModel):
    picks: list[PartitionPick] = Field(min_length=1, max_length=20)


def _age_class(value: str) -> str:
    text = value.strip()
    if not re.fullmatch(r"\d{1,3}", text):
        return "rejected_invalid"
    age = int(text)
    if age < 18:
        return "rejected_too_young"
    return "accepted" if age <= 65 else "accepted_senior"


def grade_partitions(answer: PartitionAnswer) -> Grade:
    classes = [_age_class(p.value) for p in answer.picks]
    covered = set(classes)
    all_classes = ["rejected_too_young", "accepted", "accepted_senior", "rejected_invalid"]
    wrong = [p.value for p, c in zip(answer.picks, classes, strict=True) if p.expected != c]
    duplicates = len(classes) - len(covered)
    label = {
        "rejected_too_young": "under 18",
        "accepted": "18 to 65",
        "accepted_senior": "over 65",
        "rejected_invalid": "not a number",
    }
    return Grade(
        (
            partial(
                "Every partition covered",
                len(covered),
                4,
                50,
                "One value from each of the four partitions."
                if len(covered) == 4
                else "No value for: "
                + ", ".join(label[c] for c in all_classes if c not in covered)
                + ". Don't forget invalid input such as text.",
            ),
            check(
                "Expected outcomes",
                not wrong,
                30,
                "Every expected outcome matches the rules.",
                f"These expected outcomes don't match the rules: {', '.join(wrong)}.",
            ),
            check(
                "One value per partition",
                duplicates == 0,
                20,
                "No wasted tests: one representative per partition.",
                "Several values fall in the same partition. One representative is enough; "
                "test the edges with boundary analysis instead.",
            ),
        )
    )


# ---------- 3. bug report ----------


class BugReportAnswer(BaseModel):
    title: Short
    steps: Long
    expected: Long
    actual: Long
    environment: Short
    severity: Literal["trivial", "minor", "major", "critical"]


_VAGUE = re.compile(r"^(bug|issue|problem|error|not working|broken)\b", re.I)


def grade_bug_report(answer: BugReportAnswer) -> Grade:
    title = answer.title.lower()
    steps = [line for line in answer.steps.splitlines() if line.strip()]
    numbered = sum(1 for line in steps if re.match(r"^\s*\d+[.)]", line))
    return Grade(
        (
            check(
                "Specific title",
                "coupon" in title
                and ("total" in title or "0" in title)
                and not _VAGUE.match(answer.title)
                and 15 <= len(answer.title) <= 120,
                20,
                "The title says what is wrong and where.",
                "Name the feature and the symptom, "
                "e.g. 'Coupon SAVE10 sets checkout total to 0.00'. "
                "Avoid starting with 'Bug' or 'Issue'.",
            ),
            check(
                "Numbered steps",
                numbered >= 3,
                20,
                "Clear numbered steps anyone can repeat.",
                "Write at least three numbered steps (1. Add item ... 2. ... 3. ...).",
            ),
            check(
                "Expected versus actual",
                bool(answer.expected and answer.actual)
                and answer.expected.lower() != answer.actual.lower()
                and ("0" in answer.actual),
                25,
                "Expected and actual are separate and the actual result is exact (0.00).",
                "State the expected total and the exact actual value you saw (0.00).",
            ),
            check(
                "Environment",
                len(answer.environment) >= 3,
                15,
                "Environment recorded, so the developer can reproduce it.",
                "Add the browser and environment (e.g. staging, Chrome 131).",
            ),
            check(
                "Severity",
                answer.severity in {"major", "critical"},
                20,
                "Right: a wrong total in checkout breaks a main flow (major or critical).",
                "A wrong checkout total breaks a main money flow: that is major or critical.",
            ),
        )
    )


# ---------- 4. severity and priority ----------

_SEVERITY_KEY = {
    "s1": ({"critical"}, {"high", "critical"}),
    "s2": ({"trivial", "minor"}, {"high", "critical"}),
    "s3": ({"critical", "major"}, {"low", "medium"}),
    "s4": ({"trivial"}, {"low"}),
}


class Rating(BaseModel):
    id: Literal["s1", "s2", "s3", "s4"]
    severity: Literal["trivial", "minor", "major", "critical"]
    priority: Literal["low", "medium", "high", "critical"]


class SeverityAnswer(BaseModel):
    ratings: list[Rating] = Field(min_length=4, max_length=4)


def grade_severity(answer: SeverityAnswer) -> Grade:
    by_id: dict[str, Rating] = {r.id: r for r in answer.ratings}
    if set(by_id) != set(_SEVERITY_KEY):
        raise InvalidError("Rate each of the four scenarios once.")
    criteria = []
    for sid, (severities, priorities) in _SEVERITY_KEY.items():
        r = by_id[sid]
        ok_s, ok_p = r.severity in severities, r.priority in priorities
        feedback = {
            (True, True): "Both right.",
            (True, False): f"Severity right; priority should be {' or '.join(sorted(priorities))}.",
            (False, True): f"Priority right; severity should be {' or '.join(sorted(severities))}.",
            (False, False): f"Expected severity {' or '.join(sorted(severities))} and priority "
            f"{' or '.join(sorted(priorities))}.",
        }[(ok_s, ok_p)]
        criteria.append(Criterion(f"Scenario {sid[1]}", 13 * ok_s + 12 * ok_p, 25, feedback))
    return Grade(tuple(criteria))


# ---------- 5. decision table ----------

_SHIPPING = {
    ("member", "50_or_more"): "free",
    ("member", "under_50"): "standard",
    ("guest", "50_or_more"): "standard",
    ("guest", "under_50"): "standard_fee",
}


class ShippingRule(BaseModel):
    customer: Literal["member", "guest"]
    order: Literal["50_or_more", "under_50"]
    outcome: Literal["free", "standard", "standard_fee"]


class DecisionAnswer(BaseModel):
    rules: list[ShippingRule] = Field(min_length=1, max_length=8)


def grade_decision_table(answer: DecisionAnswer) -> Grade:
    seen = {(r.customer, r.order): r.outcome for r in answer.rules}
    covered = len(set(seen) & set(_SHIPPING))
    correct = sum(1 for k, v in seen.items() if _SHIPPING.get(k) == v)
    return Grade(
        (
            partial(
                "All combinations",
                covered,
                4,
                40,
                "All four combinations of the two conditions are in the table."
                if covered == 4
                else "Two yes/no conditions give four combinations; add the missing rows.",
            ),
            partial(
                "Correct outcomes",
                correct,
                4,
                60,
                "Every outcome follows the rules."
                if correct == 4
                else f"{4 - correct} outcome(s) don't follow the rules. "
                "Re-read when the fee applies.",
            ),
        )
    )


# ---------- 6. Playwright failure ----------


class PlaywrightAnswer(BaseModel):
    kind: Literal["timeout", "assertion", "navigation", "flaky"]
    cause: Literal["selector_changed", "wrong_total", "server_down", "slow_network"]
    next_step: Literal["update_locator", "report_defect", "rerun", "increase_timeout"]


def grade_playwright(answer: PlaywrightAnswer) -> Grade:
    return Grade(
        (
            check(
                "Failure type",
                answer.kind == "timeout",
                30,
                "Right: 'Timeout 5000ms exceeded' while waiting for a locator.",
                "Read the first line: 'Timeout 5000ms exceeded waiting for locator'. "
                "It's a timeout.",
            ),
            check(
                "Likely cause",
                answer.cause == "selector_changed",
                40,
                "Right: the call log shows the page loaded but #pay-btn never appeared; "
                "the button now has data-testid='pay'.",
                "The page loaded (heading visible) and the snapshot shows a Pay button with "
                "data-testid='pay': the selector changed, not the network.",
            ),
            check(
                "Next step",
                answer.next_step == "update_locator",
                30,
                "Right: update the test to a stable locator "
                "such as getByRole('button', { name: 'Pay' }).",
                "Raising the timeout or rerunning hides the problem; fix the locator "
                "(prefer getByRole or getByTestId).",
            ),
        )
    )


PLAYWRIGHT_ERROR = """TimeoutError: page.click: Timeout 5000ms exceeded.
Call log:
  - waiting for locator('#pay-btn')

Page snapshot at the time of failure:
  - heading "Checkout" [level=1]
  - text: Total 90.00
  - button "Pay" [data-testid=pay]

   at checkout.spec.ts:42:14"""


MISSIONS: tuple[Mission, ...] = (
    Mission(
        id="boundary-quantity",
        title="Find the edges of a quantity field",
        skill="Boundary value analysis",
        level="beginner",
        summary="Pick the few values most likely to expose an off-by-one bug.",
        scenario="A shop's Quantity field accepts whole numbers from 1 to 10. Anything else "
        "shows 'Choose 1 to 10'.",
        task="List the values you would test and whether each should be accepted.",
        hints=("Bugs cluster at boundaries.", "Test each boundary and the value just past it."),
        article="boundary-value-analysis",
        answer_model=BoundaryAnswer,
        grader=grade_boundaries,
        form="values",
        data={},
    ),
    Mission(
        id="partitions-age",
        title="Split an age field into partitions",
        skill="Equivalence partitioning",
        level="beginner",
        summary="Cover every class of input with one value each.",
        scenario="A sign-up form asks for age. Under 18 is rejected ('too young'), 18 to 65 is "
        "accepted, over 65 is accepted with a senior discount, and anything that isn't a "
        "number is rejected.",
        task="Choose one representative value per partition and its expected outcome.",
        hints=("Invalid input is a partition too.", "Values in the same class behave the same."),
        article="equivalence-partitioning",
        answer_model=PartitionAnswer,
        grader=grade_partitions,
        form="partitions",
        data={
            "outcomes": {
                "rejected_too_young": "Rejected: too young",
                "accepted": "Accepted",
                "accepted_senior": "Accepted with senior discount",
                "rejected_invalid": "Rejected: not a number",
            }
        },
    ),
    Mission(
        id="bug-report-coupon",
        title="Write a bug report a developer can act on",
        skill="Bug reporting",
        level="beginner",
        summary="Turn what you saw into a clear, reproducible report.",
        scenario="On staging in Chrome 131 you add a 100.00 item to the cart, apply the coupon "
        "SAVE10 and the checkout total changes to 0.00 instead of 90.00.",
        task="Write the title, numbered steps, expected and actual result, environment and "
        "severity.",
        hints=("One bug per report.", "Exact values beat words like 'wrong'."),
        article="writing-bug-reports",
        answer_model=BugReportAnswer,
        grader=grade_bug_report,
        form="bug_report",
        data={},
    ),
    Mission(
        id="severity-priority",
        title="Rate severity and priority",
        skill="Severity and priority",
        level="beginner",
        summary="Separate how bad a bug is from how soon it must be fixed.",
        scenario="Four bugs arrive the day before a public launch.",
        task="Give each a severity and a priority.",
        hints=("Severity is impact; priority is urgency.", "They can disagree."),
        article="severity-vs-priority",
        answer_model=SeverityAnswer,
        grader=grade_severity,
        form="ratings",
        data={
            "scenarios": {
                "s1": "Payments fail for every customer with no workaround.",
                "s2": "The company name is misspelled on the home page.",
                "s3": "A yearly admin report crashes; it is next needed in 11 months.",
                "s4": "A tooltip in settings is 2 pixels off.",
            }
        },
    ),
    Mission(
        id="decision-table-shipping",
        title="Build a decision table for shipping",
        skill="Decision table testing",
        level="intermediate",
        summary="List every combination of conditions and the expected outcome.",
        scenario="Members get free shipping on orders of 50.00 or more. Members under 50.00 and "
        "guests of 50.00 or more pay standard shipping. Guests under 50.00 pay standard "
        "shipping plus a small-order fee.",
        task="Fill one row per combination with the outcome.",
        hints=("Two yes/no conditions make four rules.",),
        article="decision-table-testing",
        answer_model=DecisionAnswer,
        grader=grade_decision_table,
        form="decision_table",
        data={
            "outcomes": {
                "free": "Free shipping",
                "standard": "Standard shipping",
                "standard_fee": "Standard shipping plus small-order fee",
            }
        },
    ),
    Mission(
        id="playwright-timeout",
        title="Read a Playwright failure",
        skill="Automation with Playwright",
        level="intermediate",
        summary="Diagnose a failing end-to-end test from its error and page snapshot.",
        scenario="Last night's Playwright run failed with this error:\n\n" + PLAYWRIGHT_ERROR,
        task="Say what kind of failure it is, the likely cause, and the right next step.",
        hints=("Read the first line, then the call log.", "Compare the locator with the snapshot."),
        article="playwright-basics",
        answer_model=PlaywrightAnswer,
        grader=grade_playwright,
        form="playwright",
        data={},
    ),
)
BY_ID = {m.id: m for m in MISSIONS}
