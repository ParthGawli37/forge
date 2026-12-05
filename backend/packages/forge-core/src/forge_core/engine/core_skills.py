"""Skills every FORGE product gets: greeting, help, memory of user preferences, fallback.

Replies come from fixed templates filled with stored facts; nothing is generated.
"""

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from forge_core.engine.pipeline import FALLBACK_INTENT, compile_patterns
from forge_core.engine.text import NO_WORDS, YES_WORDS, normalise
from forge_core.engine.types import (
    DeletePreference,
    SetPreference,
    Skill,
    SkillResult,
    TurnContext,
)

MAX_KEY = 60
MAX_VALUE = 500


@dataclass(frozen=True)
class _Base:
    intent: str = ""
    description: str = ""
    examples: Sequence[str] = ()
    patterns: Sequence[re.Pattern[str]] = ()
    required_slots: Sequence[str] = ()
    prompts: Mapping[str, str] = field(default_factory=dict)
    training: Sequence[str] = ()
    vocabulary: Mapping[str, Sequence[str]] = field(default_factory=dict)

    def prompt_for(self, slot: str) -> str:
        return self.prompts.get(slot, f"What is the {slot}?")


def _name(ctx: TurnContext) -> str:
    return ctx.preferences.get("name") or ctx.user_name


@dataclass(frozen=True)
class Greet(_Base):
    intent: str = "greet"
    description: str = "Say hello"
    examples: Sequence[str] = ("hi", "hello", "good morning")
    patterns: Sequence[re.Pattern[str]] = compile_patterns(
        r"(hi|hello|hey|hiya|good (morning|afternoon|evening))( forge| there)?"
    )
    training: Sequence[str] = (
        "hi",
        "hello",
        "hey there",
        "good morning",
        "good evening",
        "hello forge",
        "hey how are you",
        "hi there how is it going",
        "greetings",
        "yo",
    )

    async def run(self, ctx: TurnContext, slots: Mapping[str, str]) -> SkillResult:
        return SkillResult(f"Hello {_name(ctx)}. Ask me what I can do, or say help.")


@dataclass(frozen=True)
class Thanks(_Base):
    intent: str = "thanks"
    examples: Sequence[str] = ("thanks", "thank you")
    patterns: Sequence[re.Pattern[str]] = compile_patterns(
        r"(thanks|thank you|thx|cheers)( (very|so) much)?( forge)?"
    )
    training: Sequence[str] = (
        "thanks",
        "thank you",
        "thanks a lot",
        "that helped thank you",
        "cheers",
        "great thanks",
        "thank you so much",
        "much appreciated",
        "thx",
        "ty",
        "that was helpful thanks",
        "that was useful",
        "thanks for the help",
    )

    async def run(self, ctx: TurnContext, slots: Mapping[str, str]) -> SkillResult:
        return SkillResult("You're welcome.")


@dataclass(frozen=True)
class Help(_Base):
    intent: str = "help"
    description: str = "List what I can do"
    examples: Sequence[str] = ("help", "what can you do")
    patterns: Sequence[re.Pattern[str]] = compile_patterns(
        r"help|\?|what can you do|what do you do|how (do|can) (i|you) use (you|forge|this)",
        r"(show )?(me )?(the )?commands|capabilities",
    )
    training: Sequence[str] = (
        "help",
        "what can you do",
        "what are your features",
        "how do i use this",
        "show me what you can do",
        "what commands are there",
        "i need help",
        "what kind of questions can i ask",
        "how does this work",
        "what are you able to do",
        "show your capabilities",
        "what features do you have",
        "help me please",
        "i'm lost",
        "i am stuck",
        "what can i ask",
        "what can i do with forge",
        "which questions do you understand",
        "give me examples",
    )

    async def run(self, ctx: TurnContext, slots: Mapping[str, str]) -> SkillResult:
        lines = [
            f'- {s.description} (for example: "{s.examples[0]}")'
            for s in ctx.skills
            if s.description and s.examples
        ]
        return SkillResult("Here is what I can do:\n" + "\n".join(lines))


def parse_fact(fact: str) -> tuple[str, str]:
    """Turn a stated fact into a (key, value) pair. Deterministic, documented rules."""
    fact = fact.strip().rstrip(".")
    rules: list[tuple[str, str | None]] = [
        (r"(?:call me|my name is|i am called|i'm called) (?P<v>.+)", "name"),
        (r"i (?:prefer|like) (?P<v>.+)", "preference"),
        (r"my (?P<k>[\w ]{1,40}?) (?:is|are) (?P<v>.+)", None),
    ]
    for pattern, key in rules:
        m = re.fullmatch(pattern, fact, re.IGNORECASE)
        if m:
            k = key or normalise(m.group("k"))
            return k[:MAX_KEY], m.group("v").strip()[:MAX_VALUE]
    return "note", fact[:MAX_VALUE]


@dataclass(frozen=True)
class Remember(_Base):
    intent: str = "remember"
    description: str = "Remember a preference or fact about you"
    examples: Sequence[str] = ("remember that I prefer BDD style test cases", "call me Sam")
    patterns: Sequence[re.Pattern[str]] = compile_patterns(
        r"(please )?(remember|note|save) (that )?(?P<fact>(?!something|this|a fact).+)",
        r"(please )?(remember|note|save) (something|this|a fact)( for me)?",
        r"(?P<fact>(call me|my name is) .+)",
    )
    required_slots: Sequence[str] = ("fact",)
    prompts: Mapping[str, str] = field(default_factory=lambda: {"fact": "What should I remember?"})
    training: Sequence[str] = (
        "remember that i prefer bdd",
        "please remember my team uses jira",
        "note that my name is sam",
        "save this fact",
        "keep in mind that i like pytest",
        "remember something",
        "call me sam",
        "my favourite tool is playwright remember it",
        "dont forget that i work on mobile apps",
    )

    async def run(self, ctx: TurnContext, slots: Mapping[str, str]) -> SkillResult:
        key, value = parse_fact(slots["fact"])
        return SkillResult(
            f"Got it. I'll remember your {key}: {value}.", effects=(SetPreference(key, value),)
        )


@dataclass(frozen=True)
class Recall(_Base):
    intent: str = "recall"
    description: str = "Tell you what I remember about you"
    examples: Sequence[str] = ("what do you remember about me", "what is my name")
    patterns: Sequence[re.Pattern[str]] = compile_patterns(
        r"what do you (remember|know)( about me)?",
        r"what(?: is|'s| are) my (?P<key>[\w ]{1,40})",
        r"(do you remember|what did i say about) my (?P<key>[\w ]{1,40})",
    )
    training: Sequence[str] = (
        "what do you remember about me",
        "what is my name",
        "what do you know about me",
        "tell me what you remember",
        "what are my preferences",
        "do you remember my preference",
        "what did i tell you",
        "what have i told you about myself",
        "tell me what you know about me",
        "show what you saved",
        "do you remember me",
        "what preferences did i give you",
        "what name did i give you",
        "show my saved facts",
        "list what you remember",
        "tell me my preference",
    )

    async def run(self, ctx: TurnContext, slots: Mapping[str, str]) -> SkillResult:
        prefs = ctx.preferences
        key = normalise(slots["key"]) if slots.get("key") else None
        if key:
            if key in prefs:
                return SkillResult(f"Your {key} is {prefs[key]}.")
            return SkillResult(f"You haven't told me your {key}.")
        if not prefs:
            return SkillResult("I don't remember anything about you yet.")
        items = "\n".join(f"- {k}: {v}" for k, v in sorted(prefs.items()))
        return SkillResult(f"Here is what I remember:\n{items}")


@dataclass(frozen=True)
class Forget(_Base):
    intent: str = "forget"
    description: str = "Forget something you told me"
    examples: Sequence[str] = ("forget my name", "forget everything")
    patterns: Sequence[re.Pattern[str]] = compile_patterns(
        r"forget (about )?my (?P<key>[\w ]{1,40})",
        r"forget (?P<all>everything|all|all of it)( about me)?",
    )
    training: Sequence[str] = (
        "forget my name",
        "forget everything",
        "delete what you know about me",
        "erase my preferences",
        "forget my preference",
        "remove my saved facts",
        "clear your memory of me",
        "stop remembering my name",
        "remove my name",
        "delete what you remember",
        "forget what i told you",
        "remove everything you saved",
    )

    async def run(self, ctx: TurnContext, slots: Mapping[str, str]) -> SkillResult:
        if slots.get("all"):
            answer = normalise(slots.get("confirm", ""))
            if not answer:
                return SkillResult(
                    "This deletes everything I remember about you in this workspace. Are you sure?",
                    ask_slot="confirm",
                )
            if answer in YES_WORDS:
                return SkillResult("Done. I've forgotten everything.", (DeletePreference(None),))
            if answer in NO_WORDS:
                return SkillResult("OK, I'll keep what I know.")
            return SkillResult("Please answer yes or no.", ask_slot="confirm")
        key = normalise(slots["key"])
        if key not in ctx.preferences:
            return SkillResult(f"I don't have your {key} saved.")
        return SkillResult(f"I've forgotten your {key}.", (DeletePreference(key),))


@dataclass(frozen=True)
class Fallback(_Base):
    intent: str = FALLBACK_INTENT

    async def run(self, ctx: TurnContext, slots: Mapping[str, str]) -> SkillResult:
        suggestions = ", ".join(f'"{s.examples[0]}"' for s in ctx.skills if s.examples)
        return SkillResult(f"I didn't understand that. You can try: {suggestions}.")


def core_skills() -> list[Skill]:
    """Order matters: earlier skills win when two patterns match the same message."""
    return [Greet(), Thanks(), Help(), Recall(), Forget(), Remember(), Fallback()]
