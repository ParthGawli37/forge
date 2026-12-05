"""The assistant's test-design skills, end to end through the composed engine (no database)."""

import uuid

import pytest

from forge_app.assistant.engine import build_engine
from forge_core.conversation.state import DialogueState
from forge_core.engine import Engine, TurnContext, TurnResult
from testforge.assistant.design import parse_parameters
from testforge.techniques.boundaries import TechniqueError

pytestmark = pytest.mark.anyio


class Chat:
    def __init__(self) -> None:
        self.engine: Engine = build_engine()
        self.state = DialogueState()

    async def say(self, text: str) -> TurnResult:
        ctx = TurnContext(uuid.uuid4(), uuid.uuid4(), "Ada", {}, self.state, self.engine.skills)
        result = await self.engine.respond(text, ctx)
        self.state = DialogueState.from_json(result.state.to_json())
        return result


async def test_boundary_values_for_a_range() -> None:
    result = await Chat().say("Boundary values for age between 18 and 65")
    assert result.understanding.intent == "tf_boundary_values"
    assert result.text.splitlines()[1:7] == [
        "- 17: invalid (just below the minimum)",
        "- 18: valid (the minimum)",
        "- 19: valid (just above the minimum)",
        "- 64: valid (just below the maximum)",
        "- 65: valid (the maximum)",
        "- 66: invalid (just above the maximum)",
    ]


async def test_boundary_step_follows_the_inputs_precision() -> None:
    text = (await Chat().say("boundary values between 0.01 and 999.99")).text
    assert "- 0: invalid" in text and "- 1000: invalid" in text and "- 0.02: valid" in text


async def test_reversed_range_is_explained() -> None:
    text = (await Chat().say("boundary values between 10 and 1")).text
    assert text == "The minimum (10) is greater than the maximum (1)."


async def test_partitions() -> None:
    result = await Chat().say("equivalence partitions between 1 and 100")
    assert result.understanding.intent == "tf_partitions"
    assert "- within the range (valid): try 50" in result.text


async def test_pairwise_asks_for_parameters_then_generates() -> None:
    chat = Chat()
    asked = await chat.say("make pairwise combinations for my test parameters")
    assert asked.understanding.intent == "tf_pairwise", asked.trace
    assert asked.text.startswith("List the parameters")
    result = await chat.say("browser: chrome, firefox, safari; os: windows, mac; lang: en, de")
    assert result.text.startswith("6 combinations cover every pair of values")
    assert "(all combinations would be 12)" in result.text


async def test_decision_table() -> None:
    result = await Chat().say("decision table for logged in, has items and coupon valid")
    assert result.text.startswith("8 rules for 3 conditions")
    assert "Rule 1: logged in Y, has items Y, coupon valid Y" in result.text


async def test_risk_score_in_either_order() -> None:
    assert "= 20 (high)" in (await Chat().say("risk likelihood 4 impact 5")).text
    assert (
        "likelihood 2 x impact 3 = 6 (medium)"
        in (await Chat().say("risk impact 3 likelihood 2")).text
    )
    assert "from 1 to 5" in (await Chat().say("risk likelihood 9 impact 5")).text


def test_parameter_spec_parsing() -> None:
    assert parse_parameters("a: 1, 2; b: x") == {"a": ["1", "2"], "b": ["x"]}
    with pytest.raises(TechniqueError, match="browser: chrome"):
        parse_parameters("chrome, firefox")
