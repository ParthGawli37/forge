"""Test-design skills: the assistant runs the deterministic techniques and explains the result.

Each skill has an anchored rule (exact phrasing wins outright) plus training sentences for the
classifier. Entities ``{range}`` ("between 1 and 100") and ``{number}`` are recognised by FORGE
CORE; ``{topic}`` is a knowledge-base term such as "boundary values".
"""

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation

from forge_core.engine import Skill, SkillResult, StartRun, TurnContext
from forge_core.engine.pipeline import compile_patterns
from testforge.techniques.boundaries import TechniqueError, boundary_values, fmt, partitions
from testforge.techniques.decision_table import decision_table
from testforge.techniques.pairwise import pairwise
from testforge.techniques.risk import score_risk

NUM = r"-?\d+(?:\.\d+)?"
_RANGE = re.compile(rf"^({NUM})\.\.({NUM})$")
_NUMBERS = re.compile(rf"(?<![\w.]){NUM}(?![\w.])")
MAX_ROWS_SHOWN = 30


def _range(slots: Mapping[str, str]) -> tuple[Decimal, Decimal] | None:
    if slots.get("low") and slots.get("high"):
        raw = (slots["low"], slots["high"])
    elif m := _RANGE.match(slots.get("range", "")):
        raw = (m.group(1), m.group(2))
    else:
        nums = _NUMBERS.findall(slots.get("_text", ""))
        if len(nums) < 2:
            return None
        raw = (nums[0], nums[1])
    try:
        return Decimal(raw[0]), Decimal(raw[1])
    except InvalidOperation:
        return None


def _step(low: Decimal, high: Decimal) -> Decimal:
    """The smallest change at the inputs' precision: 1 for 1..100, 0.01 for 0.50..99.99."""
    places = max(-low.as_tuple().exponent, -high.as_tuple().exponent, 0)  # type: ignore[operator]
    return Decimal(1).scaleb(-places)


@dataclass(frozen=True)
class _DesignSkill:
    intent: str = ""
    description: str = ""
    examples: Sequence[str] = ()
    patterns: Sequence[re.Pattern[str]] = ()
    required_slots: Sequence[str] = ()
    training: Sequence[str] = ()
    vocabulary: Mapping[str, Sequence[str]] = field(default_factory=dict)
    prompt: str = ""

    def prompt_for(self, slot: str) -> str:
        return self.prompt


_RANGE_PROMPT = 'Which range? For example: "between 1 and 100" or "0.01 to 999.99".'


@dataclass(frozen=True)
class BoundaryValues(_DesignSkill):
    intent: str = "tf_boundary_values"
    description: str = "Generate boundary values for a numeric range"
    examples: Sequence[str] = ("boundary values between 1 and 100",)
    patterns: Sequence[re.Pattern[str]] = compile_patterns(
        rf"(?:give me |generate |list |show |what are )?(?:the )?"
        rf"(?:boundary values?|boundary tests?|bva|boundaries|edge values)"
        rf"(?: for)?(?: an?| the)?(?: [\w-]+){{0,3}}? (?:between|from) (?P<low>{NUM}) "
        rf"(?:and|to) (?P<high>{NUM})"
    )
    training: Sequence[str] = (
        "{topic} {range}",
        "give me {topic} {range}",
        "generate {topic} {range}",
        "{topic} for an age field {range}",
        "what values should i test {range}",
        "which values should i test for a field that accepts {range}",
        "test values for a quantity {range}",
        "edge cases for a number {range}",
        "what are the edges {range}",
    )
    prompt: str = _RANGE_PROMPT

    async def run(self, ctx: TurnContext, slots: Mapping[str, str]) -> SkillResult:
        bounds = _range(slots)
        if bounds is None:
            return SkillResult(_RANGE_PROMPT, ask_slot="range")
        low, high = bounds
        try:
            values = boundary_values(low, high, _step(low, high), three_point=True)
        except TechniqueError as exc:
            return SkillResult(str(exc))
        lines = [
            f"- {fmt(v.value)}: {'valid' if v.valid else 'invalid'} ({v.reason})" for v in values
        ]
        return SkillResult(
            f"Boundary values for {fmt(low)} to {fmt(high)} (three-point BVA):\n"
            + "\n".join(lines)
            + "\nAlso check the field's real limits: column size, empty input, and non-numbers."
        )


@dataclass(frozen=True)
class Partitions(_DesignSkill):
    intent: str = "tf_partitions"
    description: str = "Split a numeric range into equivalence partitions"
    examples: Sequence[str] = ("equivalence partitions between 18 and 65",)
    patterns: Sequence[re.Pattern[str]] = compile_patterns(
        rf"(?:give me |generate |list |show |what are )?(?:the )?"
        rf"(?:equivalence (?:partitions?|classes)|partitions)"
        rf"(?: for)?(?: an?| the)?(?: [\w-]+){{0,3}}? (?:between|from) (?P<low>{NUM}) "
        rf"(?:and|to) (?P<high>{NUM})"
    )
    training: Sequence[str] = (
        "{topic} partitions {range}",
        "partition the input {range}",
        "what classes should i test {range}",
        "split {range} into classes",
        "valid and invalid classes {range}",
    )
    prompt: str = _RANGE_PROMPT

    async def run(self, ctx: TurnContext, slots: Mapping[str, str]) -> SkillResult:
        bounds = _range(slots)
        if bounds is None:
            return SkillResult(_RANGE_PROMPT, ask_slot="range")
        low, high = bounds
        try:
            parts = partitions(low, high, _step(low, high))
        except TechniqueError as exc:
            return SkillResult(str(exc))
        lines = [
            f"- {p.name} ({'valid' if p.valid else 'invalid'}): try {fmt(p.representative)}"
            for p in parts
        ]
        return SkillResult(
            f"Equivalence partitions for {fmt(low)} to {fmt(high)}:\n"
            + "\n".join(lines)
            + "\nOne value per partition is enough; add boundary values at each edge."
        )


def parse_parameters(spec: str) -> dict[str, list[str]]:
    """``browser: chrome, firefox; os: windows, mac`` -> {"browser": [...], "os": [...]}."""
    params: dict[str, list[str]] = {}
    for part in spec.split(";"):
        name, sep, values = part.partition(":")
        if not sep or not name.strip():
            raise TechniqueError(
                'Write parameters like "browser: chrome, firefox; os: windows, mac".'
            )
        params[name.strip()] = [v.strip() for v in values.split(",") if v.strip()]
    return params


@dataclass(frozen=True)
class Pairwise(_DesignSkill):
    intent: str = "tf_pairwise"
    description: str = "Generate pairwise combinations of parameters"
    examples: Sequence[str] = ("pairwise for browser: chrome, firefox; os: windows, mac",)
    patterns: Sequence[re.Pattern[str]] = compile_patterns(
        r"(?:generate |give me |make )?(?:a )?(?:pairwise|all[- ]pairs|combinations)"
        r"(?: tests| combinations| table)?(?: for| of)?:? (?P<spec>[^:]+:.+)"
    )
    training: Sequence[str] = (
        "{topic} for my parameters",
        "generate {topic} combinations",
        "combine these parameters",
        "reduce my test combinations",
    )
    prompt: str = 'List the parameters like "browser: chrome, firefox; os: windows, mac".'

    async def run(self, ctx: TurnContext, slots: Mapping[str, str]) -> SkillResult:
        spec = slots.get("spec")
        if not spec:
            return SkillResult(self.prompt, ask_slot="spec")
        try:
            params = parse_parameters(spec)
            names, rows = pairwise(params)
        except TechniqueError as exc:
            return SkillResult(str(exc))
        full = 1
        for values in params.values():
            full *= len(set(values))
        shown = rows[:MAX_ROWS_SHOWN]
        table = "\n".join(
            f"{i}. " + ", ".join(f"{n}={v}" for n, v in zip(names, row, strict=True))
            for i, row in enumerate(shown, 1)
        )
        more = f"\n...and {len(rows) - len(shown)} more." if len(rows) > len(shown) else ""
        return SkillResult(
            f"{len(rows)} combinations cover every pair of values "
            f"(all combinations would be {full}):\n{table}{more}"
        )


@dataclass(frozen=True)
class DecisionTable(_DesignSkill):
    intent: str = "tf_decision_table"
    description: str = "Build a decision table from conditions"
    examples: Sequence[str] = ("decision table for logged in, has items, coupon valid",)
    patterns: Sequence[re.Pattern[str]] = compile_patterns(
        r"(?:build |make |generate |create )?(?:a )?decision table"
        r"(?: for| with)?:? (?P<conditions>.+)"
    )
    training: Sequence[str] = (
        "{topic} for these conditions",
        "make a {topic}",
        "all combinations of these conditions",
        "rules for these business conditions",
    )
    prompt: str = 'Which conditions? For example: "logged in, has items, coupon valid".'

    async def run(self, ctx: TurnContext, slots: Mapping[str, str]) -> SkillResult:
        raw = slots.get("conditions")
        if not raw:
            return SkillResult(self.prompt, ask_slot="conditions")
        names = [c.strip() for c in re.split(r",| and ", raw) if c.strip()]
        try:
            rules = decision_table(names)
        except TechniqueError as exc:
            return SkillResult(str(exc))
        lines = [
            f"Rule {i}: " + ", ".join(f"{n} {'Y' if v else 'N'}" for n, v in rule.items())
            for i, rule in enumerate(rules, 1)
        ]
        return SkillResult(
            f"{len(rules)} rules for {len(rules[0])} conditions:\n"
            + "\n".join(lines)
            + "\nWrite the expected outcome for each rule; rules with the same outcome where one "
            "condition doesn't matter can be merged."
        )


@dataclass(frozen=True)
class RiskScore(_DesignSkill):
    intent: str = "tf_risk"
    description: str = "Score a risk from likelihood and impact (1 to 5)"
    examples: Sequence[str] = ("risk with likelihood 4 and impact 5",)
    patterns: Sequence[re.Pattern[str]] = compile_patterns(
        r"(?:score |rate |calculate |what is the )?(?:the )?risk(?: score)?(?: for| with| of)?"
        r" likelihood (?P<likelihood>\d+)(?: and|,)? impact (?P<impact>\d+)",
        r"(?:score |rate |calculate )?(?:the )?risk(?: score)?(?: for| with| of)?"
        r" impact (?P<impact>\d+)(?: and|,)? likelihood (?P<likelihood>\d+)",
    )
    training: Sequence[str] = (
        "risk score likelihood {number} impact {number}",
        "how risky is it with likelihood {number} and impact {number}",
        "rate this risk {number} and {number}",
        "calculate risk {number} times {number}",
    )
    prompt: str = 'Give likelihood and impact from 1 to 5, like "likelihood 4 impact 5".'

    async def run(self, ctx: TurnContext, slots: Mapping[str, str]) -> SkillResult:
        try:
            if slots.get("likelihood") and slots.get("impact"):
                likelihood, impact = int(slots["likelihood"]), int(slots["impact"])
            else:
                nums = [int(n) for n in re.findall(r"\b\d+\b", slots.get("_text", ""))][:2]
                if len(nums) < 2:
                    return SkillResult(self.prompt)
                likelihood, impact = nums
            risk = score_risk(likelihood, impact)
        except TechniqueError as exc:
            return SkillResult(str(exc))
        return SkillResult(
            f"Risk = likelihood {risk.likelihood} x impact {risk.impact} = {risk.score} "
            f"({risk.level}). {risk.advice}"
        )


@dataclass(frozen=True)
class PlanBoundaryCases(_DesignSkill):
    """Turns a request into an agent run; the runtime stops for approval before saving."""

    intent: str = "tf_plan_boundary_cases"
    description: str = "Plan boundary test cases into a project (you approve before saving)"
    examples: Sequence[str] = (
        "create boundary test cases for Quantity between 1 and 10 in Checkout",
    )
    patterns: Sequence[re.Pattern[str]] = compile_patterns(
        rf"(?:please )?(?:create|generate|write|add|make) (?:boundary(?: value)? )?(?:test )?cases "
        rf"for (?:the )?(?P<field>[\w -]{{1,60}}?)(?: field)? (?:between|from) (?P<low>{NUM}) "
        rf"(?:and|to) (?P<high>{NUM}) (?:in|into|for) (?:the )?"
        rf"(?P<project>.{{1,200}}?)(?: project)?"
    )
    training: Sequence[str] = (
        "create boundary test cases for age {range} in {project}",
        "add boundary cases {range} to {project}",
        "write test cases for the quantity field {range} in {project}",
        "generate boundary tests {range} and save them in {project}",
    )
    prompt: str = (
        'Tell me the field, range and project, like "create boundary test cases for Quantity '
        'between 1 and 10 in Checkout".'
    )

    async def run(self, ctx: TurnContext, slots: Mapping[str, str]) -> SkillResult:
        bounds = _range(slots)
        project = slots.get("project")
        field = slots.get("field") or "the field"
        if bounds is None or not project:
            return SkillResult(self.prompt)
        low, high = bounds
        params = {
            "project": project,
            "field": field,
            "min": str(low),
            "max": str(high),
            "step": str(_step(low, high)),
        }
        return SkillResult(
            f"Plan: find {project}, design boundary cases for {field} from {fmt(low)} to "
            f"{fmt(high)}, then save them as drafts once you approve.",
            effects=(StartRun("boundary_test_cases", params),),
        )


def design_skills() -> list[Skill]:
    return [
        PlanBoundaryCases(),
        BoundaryValues(),
        Partitions(),
        Pairwise(),
        DecisionTable(),
        RiskScore(),
    ]
