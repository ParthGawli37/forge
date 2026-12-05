"""The native engine without a database: understanding, frames, slot filling, memory effects."""

import uuid
from collections.abc import Mapping

import pytest

from forge_core.conversation.state import DialogueState
from forge_core.engine import DeletePreference, Engine, SetPreference, TurnContext, TurnResult
from forge_core.engine.core_skills import Greet, core_skills, parse_fact
from forge_core.engine.text import clean, normalise


class Chat:
    """Drives the engine turn by turn, carrying state and applying effects like the service."""

    def __init__(self, preferences: Mapping[str, str] | None = None) -> None:
        self.engine = Engine(core_skills())
        self.state = DialogueState()
        self.prefs: dict[str, str] = dict(preferences or {})

    async def say(self, text: str) -> TurnResult:
        ctx = TurnContext(
            uuid.uuid4(), uuid.uuid4(), "Ada", dict(self.prefs), self.state, self.engine.skills
        )
        result = await self.engine.respond(text, ctx)
        # Round-trip through JSON exactly as the database does.
        self.state = DialogueState.from_json(result.state.to_json())
        for effect in result.effects:
            if isinstance(effect, SetPreference):
                self.prefs[effect.key] = effect.value
            elif isinstance(effect, DeletePreference):
                if effect.key is None:
                    self.prefs.clear()
                else:
                    self.prefs.pop(effect.key, None)
        return result


pytestmark = pytest.mark.anyio


@pytest.mark.parametrize(
    ("text", "intent"),
    [
        ("Hi", "greet"),
        ("good morning FORGE!", "greet"),
        ("thank you so much", "thanks"),
        ("What can you do?", "help"),
        ("remember that I prefer pytest", "remember"),
        ("Call me Sam", "remember"),
        ("what's my name", "recall"),
        ("What do you remember about me?", "recall"),
        ("forget my name", "forget"),
        ("forget everything", "forget"),
        ("deploy to production", "unknown"),
    ],
)
def test_rule_stage_classifies_core_intents(text: str, intent: str) -> None:
    understanding = Engine(core_skills()).understand(clean(text))
    assert understanding.intent == intent
    assert understanding.confidence == (0.0 if intent == "unknown" else 1.0)


async def test_missing_slot_is_asked_for_then_filled_by_the_next_message() -> None:
    chat = Chat()
    asked = await chat.say("remember something")
    assert asked.text == "What should I remember?"
    assert chat.state.pending_slot == "fact"

    filled = await chat.say("My favourite browser is Firefox")
    assert filled.understanding.method == "slot_fill"
    assert filled.text == "Got it. I'll remember your favourite browser: Firefox."
    assert chat.prefs == {"favourite browser": "Firefox"}
    assert chat.state.pending_slot is None


async def test_an_explicit_new_request_interrupts_a_pending_question() -> None:
    chat = Chat()
    await chat.say("remember something")
    result = await chat.say("help")
    assert result.understanding.intent == "help"
    assert chat.state.active_intent is None
    assert chat.prefs == {}


async def test_cancel_closes_the_frame_without_effects() -> None:
    chat = Chat()
    await chat.say("remember something")
    result = await chat.say("never mind")
    assert result.text == "OK, cancelled."
    assert result.effects == ()
    assert chat.state.active_intent is None


async def test_forget_everything_needs_a_yes() -> None:
    chat = Chat({"name": "Sam", "preference": "BDD"})
    assert (await chat.say("forget everything")).text.endswith("Are you sure?")
    assert (await chat.say("maybe")).text == "Please answer yes or no."
    assert chat.prefs  # nothing deleted yet
    assert (await chat.say("no")).text == "OK, I'll keep what I know."
    assert chat.prefs == {"name": "Sam", "preference": "BDD"}

    await chat.say("forget everything")
    assert (await chat.say("yes")).text == "Done. I've forgotten everything."
    assert chat.prefs == {}


async def test_remembered_name_is_used_in_later_turns() -> None:
    chat = Chat()
    await chat.say("call me Captain")
    assert (await chat.say("hello")).text.startswith("Hello Captain.")
    assert (await chat.say("what is my name?")).text == "Your name is Captain."
    await chat.say("forget my name")
    assert (await chat.say("hi")).text.startswith("Hello Ada.")


async def test_unknown_input_suggests_examples_and_help_lists_skills() -> None:
    chat = Chat()
    assert (await chat.say("make me a sandwich")).text.startswith("I didn't understand that.")
    help_text = (await chat.say("help")).text
    assert "Remember a preference" in help_text and "Forget something" in help_text


async def test_every_reply_has_a_trace() -> None:
    result = await Chat().say("remember that I prefer pairwise testing")
    assert any("understood remember" in line for line in result.trace)
    assert any("ran skill remember" in line for line in result.trace)


@pytest.mark.parametrize(
    ("fact", "expected"),
    [
        ("my name is Ada", ("name", "Ada")),
        ("I prefer Gherkin", ("preference", "Gherkin")),
        ("my team size is 4", ("team size", "4")),
        ("the build is green", ("note", "the build is green")),
    ],
)
def test_parse_fact(fact: str, expected: tuple[str, str]) -> None:
    assert parse_fact(fact) == expected


def test_state_from_unknown_version_starts_fresh() -> None:
    assert DialogueState.from_json({"v": 99, "active_intent": "x"}) == DialogueState()
    assert DialogueState.from_json(None) == DialogueState()


def test_text_normalisation() -> None:
    assert clean(f"  Hello{chr(0x2019)}s   world!! ") == "Hello's world"
    assert normalise("CALL Me  Sam.") == "call me sam"


def test_two_skills_cannot_claim_one_intent() -> None:
    with pytest.raises(ValueError, match="greet"):
        Engine([Greet(), Greet()])
