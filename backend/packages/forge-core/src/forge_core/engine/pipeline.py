"""The turn pipeline: normalise, understand (or fill a pending slot), check slots, run a skill.

Every decision is recorded in ``trace`` so a reply can always be explained.
"""

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from forge_core.conversation.state import DialogueState
from forge_core.engine.text import CANCEL_WORDS, clean
from forge_core.engine.types import Effect, Pack, Skill, TurnContext, Understanding

FALLBACK_INTENT = "unknown"
CANCEL_INTENT = "cancel"
# An explicit new request (a full rule match) may interrupt a pending question.
INTERRUPT_CONFIDENCE = 0.95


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
        self.skills: tuple[Skill, ...] = tuple(all_skills)
        self._by_intent = by_intent

    # ----- understanding -----

    def understand(self, text: str) -> Understanding:
        """Rule stage: the first skill whose anchored pattern matches the whole message wins.

        M10 adds entity extraction and a Naive Bayes stage behind the same method.
        """
        for skill in self.skills:
            for pattern in skill.patterns:
                match = pattern.fullmatch(text)
                if match:
                    slots = {k: v.strip() for k, v in match.groupdict().items() if v}
                    return Understanding(
                        skill.intent, 1.0, slots, "rule", f"pattern {pattern.pattern!r}"
                    )
        return Understanding(FALLBACK_INTENT, 0.0, {}, "fallback", "no pattern matched")

    # ----- one turn -----

    def respond(self, raw_text: str, ctx: TurnContext) -> TurnResult:
        text = clean(raw_text)
        state = ctx.state.next_turn()
        trace = [f"cleaned: {text!r}"]

        if state.awaiting and text.lower() in CANCEL_WORDS:
            trace.append(f"cancelled frame {state.active_intent}")
            understanding = Understanding(CANCEL_INTENT, 1.0, {}, "rule", "cancel word")
            closed = state.close_frame(CANCEL_INTENT)
            return TurnResult("OK, cancelled.", understanding, closed, (), trace)

        understanding = self.understand(text)
        trace.append(
            f"understood {understanding.intent} ({understanding.confidence:.2f}, "
            f"{understanding.method}: {understanding.evidence})"
        )

        if (
            state.active_intent is not None
            and state.pending_slot is not None
            and understanding.confidence < INTERRUPT_CONFIDENCE
        ):
            # Context: this message answers the question we asked last turn.
            slots = {**state.slots, state.pending_slot: text}
            understanding = Understanding(
                state.active_intent, 1.0, slots, "slot_fill", f"answer to {state.pending_slot}"
            )
            trace.append(f"filled slot {state.pending_slot} for {state.active_intent}")
        elif state.awaiting:
            trace.append(f"new request interrupts pending {state.active_intent}")
            state = state.close_frame(state.active_intent or FALLBACK_INTENT)

        return self._run(understanding, state, ctx, trace)

    def _run(
        self,
        understanding: Understanding,
        state: DialogueState,
        ctx: TurnContext,
        trace: list[str],
    ) -> TurnResult:
        skill = self._by_intent.get(understanding.intent) or self._by_intent[FALLBACK_INTENT]
        slots = dict(understanding.slots)

        missing = [s for s in skill.required_slots if not slots.get(s)]
        if missing:
            trace.append(f"missing slot {missing[0]}: asking")
            state = state.open_frame(skill.intent, slots, missing[0])
            return TurnResult(skill.prompt_for(missing[0]), understanding, state, (), trace)

        turn_ctx = TurnContext(
            ctx.workspace_id, ctx.user_id, ctx.user_name, ctx.preferences, state, self.skills
        )
        result = skill.run(turn_ctx, slots)
        trace.append(f"ran skill {skill.intent}; effects={len(result.effects)}")
        if result.ask_slot:
            state = state.open_frame(skill.intent, slots, result.ask_slot)
            trace.append(f"skill asked for {result.ask_slot}")
        else:
            state = state.close_frame(skill.intent)
        if result.focus:
            state = state.with_focus({k: dict(v) for k, v in result.focus.items()})
        return TurnResult(result.text, understanding, state, tuple(result.effects), trace)


def compile_patterns(*patterns: str) -> tuple[re.Pattern[str], ...]:
    """Patterns match the cleaned message as a whole, ignoring case; slot values keep case."""
    return tuple(re.compile(p, re.IGNORECASE) for p in patterns)


def describe(skills: Sequence[Skill]) -> Mapping[str, str]:
    return {s.intent: s.description for s in skills if s.description}
