"""The turn pipeline.

    clean text → extract entities → rules → Naive Bayes on delexicalised text
    → accept / clarify / fall back → resolve references and pending slots → ask or run a skill

Every decision is written to ``trace`` so any reply can be explained.
"""

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from forge_core.conversation.state import DialogueState
from forge_core.engine.nlu.entities import Entity, delexicalise, extract, first_of
from forge_core.engine.nlu.naive_bayes import NaiveBayes
from forge_core.engine.text import CANCEL_WORDS, YES_WORDS, clean, normalise
from forge_core.engine.types import (
    Effect,
    Pack,
    Skill,
    TurnContext,
    TurnEnv,
    Understanding,
)

FALLBACK_INTENT = "unknown"
CANCEL_INTENT = "cancel"
CLARIFY_INTENT = "_clarify"
# Every skill receives the cleaned message as this slot (after a clarification: the original).
TEXT_SLOT = "_text"
# A full rule match may interrupt a pending question; classifier guesses may not.
INTERRUPT_CONFIDENCE = 0.95
# Decision policy for the classifier (tuned on training data, checked by the held-out eval):
ACCEPT = 0.5  # act when the top intent has at least this probability...
MARGIN = 2.0  # ...and is at least this many times as likely as the runner-up
CLARIFY = 0.3  # otherwise, if the top intent is at least this likely, ask which was meant
MIN_COVERAGE = 0.5  # fewer known words than this share: the message is out of scope
REFERENCE = re.compile(r"\b(it|its|that|this|same|there|them|those)\b", re.IGNORECASE)
_FIRST = re.compile(r"^(1|one|first|the first( one)?|option 1|a)$")
_SECOND = re.compile(r"^(2|two|second|the second( one)?|option 2|b)$")


@dataclass(frozen=True, slots=True)
class TurnResult:
    text: str
    understanding: Understanding
    state: DialogueState
    effects: Sequence[Effect] = ()
    trace: list[str] = field(default_factory=list)


class Engine:
    def __init__(self, skills: Sequence[Skill], packs: Sequence[Pack] = ()) -> None:
        all_skills = [*skills, *(s for pack in packs for s in pack.skills)]
        by_intent: dict[str, Skill] = {}
        for skill in all_skills:
            if skill.intent in by_intent:
                raise ValueError(f"Two skills claim intent {skill.intent!r}")
            by_intent[skill.intent] = skill
        if FALLBACK_INTENT not in by_intent:
            raise ValueError("An engine needs a fallback skill")
        self.skills: tuple[Skill, ...] = tuple(all_skills)
        self._by_intent = by_intent
        self.vocabulary: dict[str, list[str]] = {}
        for skill in all_skills:
            for etype, terms in skill.vocabulary.items():
                self.vocabulary.setdefault(etype, []).extend(terms)
        samples = [
            (text, s.intent)
            for s in all_skills
            if s.intent != FALLBACK_INTENT
            for text in s.training
        ]
        self.classifier = NaiveBayes().fit(samples)

    def skill(self, intent: str) -> Skill:
        return self._by_intent[intent]

    # ----- understanding -----

    def entities(self, text: str, env: TurnEnv) -> list[Entity]:
        vocab: dict[str, list[str]] = {k: list(v) for k, v in self.vocabulary.items()}
        for etype, terms in env.vocabularies.items():
            vocab.setdefault(etype, []).extend(terms)
        return extract(text, vocab)

    def understand(self, text: str, env: TurnEnv | None = None) -> Understanding:
        env = env or TurnEnv()
        entities = self.entities(text, env)
        slots = first_of(entities)

        for skill in self.skills:
            for pattern in skill.patterns:
                match = pattern.fullmatch(text)
                if match:
                    groups = {k: v.strip() for k, v in match.groupdict().items() if v}
                    return Understanding(
                        skill.intent,
                        1.0,
                        {**slots, **groups},
                        "rule",
                        f"pattern {pattern.pattern!r}",
                    )

        delex = delexicalise(text, entities)
        coverage = self.classifier.coverage(delex)
        if not self.classifier.known_words(delex) or coverage < MIN_COVERAGE:
            evidence = f"{delex!r}: only {coverage:.0%} of words known"
            return Understanding(FALLBACK_INTENT, 0.0, slots, "fallback", evidence)
        ranked = self.classifier.rank(delex)
        top = ranked[0]
        runner_up = ranked[1].probability if len(ranked) > 1 else 0.0
        alternatives = tuple((s.intent, round(s.probability, 3)) for s in ranked[:3])
        evidence = f"{delex!r} -> " + ", ".join(f"{i} {p:.2f}" for i, p in alternatives)
        if top.probability >= ACCEPT and top.probability >= MARGIN * runner_up:
            return Understanding(
                top.intent, top.probability, slots, "naive_bayes", evidence, alternatives
            )
        if top.probability >= CLARIFY and len(ranked) > 1:
            return Understanding(
                CLARIFY_INTENT, top.probability, slots, "clarify", evidence, alternatives
            )
        return Understanding(
            FALLBACK_INTENT, top.probability, slots, "fallback", evidence, alternatives
        )

    # ----- one turn -----

    async def respond(self, raw_text: str, ctx: TurnContext) -> TurnResult:
        text = clean(raw_text)
        state = ctx.state.next_turn()
        trace = [f"cleaned: {text!r}"]

        if state.awaiting and text.lower() in CANCEL_WORDS:
            trace.append(f"cancelled frame {state.active_intent}")
            understanding = Understanding(CANCEL_INTENT, 1.0, {}, "rule", "cancel word")
            closed = state.close_frame(CANCEL_INTENT)
            return TurnResult("OK, cancelled.", understanding, closed, (), trace)

        if state.active_intent == CLARIFY_INTENT:
            return await self._answer_clarification(text, state, ctx, trace)

        understanding = self.understand(text, ctx.env)
        trace.append(
            f"understood {understanding.intent} ({understanding.confidence:.2f}, "
            f"{understanding.method}: {understanding.evidence})"
        )

        if (
            state.active_intent is not None
            and state.pending_slot is not None
            and understanding.confidence < INTERRUPT_CONFIDENCE
        ):
            # Context: this message answers the question asked last turn. Prefer a recognised
            # entity of the slot's type ("Checkout" for a project), else the whole message.
            value = understanding.slots.get(state.pending_slot, text)
            slots = {**state.slots, state.pending_slot: value}
            understanding = Understanding(
                state.active_intent, 1.0, slots, "slot_fill", f"answer to {state.pending_slot}"
            )
            trace.append(f"filled slot {state.pending_slot} for {state.active_intent}")
        elif state.awaiting:
            trace.append(f"new request interrupts pending {state.active_intent}")
            state = state.close_frame(state.active_intent or FALLBACK_INTENT)

        if understanding.intent == CLARIFY_INTENT:
            return self._ask_clarification(understanding, text, state, trace)
        return await self._run(understanding, text, state, ctx, trace)

    def _ask_clarification(
        self, understanding: Understanding, text: str, state: DialogueState, trace: list[str]
    ) -> TurnResult:
        first, second = (i for i, _ in understanding.alternatives[:2])
        slots = {"option_1": first, "option_2": second}
        slots.update({f"orig:{k}": v for k, v in understanding.slots.items()})
        slots[f"orig:{TEXT_SLOT}"] = text
        a, b = self._by_intent[first], self._by_intent[second]
        trace.append(f"asking to choose between {first} and {second}")
        text = (
            f"I'm not sure what you meant. Did you mean:\n1. {a.description or first}\n"
            f"2. {b.description or second}\nAnswer 1 or 2, or rephrase."
        )
        return TurnResult(
            text, understanding, state.open_frame(CLARIFY_INTENT, slots, "choice"), (), trace
        )

    async def _answer_clarification(
        self, text: str, state: DialogueState, ctx: TurnContext, trace: list[str]
    ) -> TurnResult:
        answer = normalise(text)
        options = {"1": state.slots["option_1"], "2": state.slots["option_2"]}
        chosen = (
            options["1"]
            if _FIRST.match(answer) or answer in YES_WORDS
            else options["2"]
            if _SECOND.match(answer)
            else None
        )
        original = {k[5:]: v for k, v in state.slots.items() if k.startswith("orig:")}
        state = state.close_frame(CLARIFY_INTENT)
        if chosen is None:
            trace.append("clarification not answered; treating as a new message")
            return await self.respond(text, _with_state(ctx, state))
        trace.append(f"user chose {chosen}")
        understanding = Understanding(chosen, 1.0, original, "clarify", f"chose {chosen}")
        return await self._run(understanding, text, state, ctx, trace)

    async def _run(
        self,
        understanding: Understanding,
        text: str,
        state: DialogueState,
        ctx: TurnContext,
        trace: list[str],
    ) -> TurnResult:
        skill = self._by_intent.get(understanding.intent) or self._by_intent[FALLBACK_INTENT]
        slots = dict(understanding.slots)
        if understanding.method != "clarify":
            # Skills that search (e.g. the knowledge base) need the user's own words.
            slots[TEXT_SLOT] = text

        # Reference resolution: "how many cases does it have?" uses the project in focus.
        for slot in skill.required_slots:
            if not slots.get(slot) and slot in state.focus and REFERENCE.search(text):
                slots[slot] = state.focus[slot]["value"]
                trace.append(f"resolved reference: {slot} = {slots[slot]!r} from focus")

        missing = [s for s in skill.required_slots if not slots.get(s)]
        if missing:
            trace.append(f"missing slot {missing[0]}: asking")
            state = state.open_frame(skill.intent, slots, missing[0])
            return TurnResult(skill.prompt_for(missing[0]), understanding, state, (), trace)

        result = await skill.run(_with_state(ctx, state, self.skills), slots)
        trace.append(f"ran skill {skill.intent}; effects={len(result.effects)}")
        if result.ask_slot:
            state = state.open_frame(skill.intent, slots, result.ask_slot)
            trace.append(f"skill asked for {result.ask_slot}")
        else:
            state = state.close_frame(skill.intent)
        if result.focus:
            state = state.with_focus({k: dict(v) for k, v in result.focus.items()})
        return TurnResult(result.text, understanding, state, tuple(result.effects), trace)


def _with_state(
    ctx: TurnContext, state: DialogueState, skills: Sequence[Skill] | None = None
) -> TurnContext:
    return TurnContext(
        ctx.workspace_id,
        ctx.user_id,
        ctx.user_name,
        ctx.preferences,
        state,
        skills if skills is not None else ctx.skills,
        ctx.env,
    )


def compile_patterns(*patterns: str) -> tuple[re.Pattern[str], ...]:
    """Patterns match the cleaned message as a whole, ignoring case; slot values keep case."""
    return tuple(re.compile(p, re.IGNORECASE) for p in patterns)


def describe(skills: Sequence[Skill]) -> Mapping[str, str]:
    return {s.intent: s.description for s in skills if s.description}
