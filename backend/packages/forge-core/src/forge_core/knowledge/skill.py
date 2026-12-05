"""The ``ask_knowledge`` skill: answer a QA question by quoting the best matching article
section and citing it. Nothing is generated; if nothing matches, it says so."""

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from forge_core.engine.pipeline import REFERENCE, TEXT_SLOT
from forge_core.engine.types import SkillResult, TurnContext
from forge_core.knowledge.search import (
    HIGHLIGHT_END,
    HIGHLIGHT_START,
    SERVICE,
    KnowledgeHit,
    KnowledgeSearcher,
)

TOPIC = "topic"
MAX_ANSWER = 900


def searcher(ctx: TurnContext) -> KnowledgeSearcher:
    service = ctx.service(SERVICE)
    if not isinstance(service, KnowledgeSearcher):
        raise TypeError("The knowledge service does not implement KnowledgeSearcher")
    return service


def trim(content: str, limit: int = MAX_ANSWER) -> str:
    """Whole paragraphs (or list items) up to ``limit`` characters; always at least one."""
    out: list[str] = []
    for block in re.split(r"\n\s*\n", content.strip()):
        if out and sum(len(b) + 2 for b in out) + len(block) > limit:
            out.append("...")
            break
        out.append(block)
    return "\n\n".join(out)


def citation(hit: KnowledgeHit) -> str:
    section = "" if hit.heading == hit.title else f', section "{hit.heading}"'
    return f'Source: "{hit.title}"{section} in the Knowledge base.'


@dataclass(frozen=True)
class AskKnowledge:
    intent: str = "ask_knowledge"
    description: str = "Explain a QA concept from the Knowledge base"
    examples: Sequence[str] = ("what is boundary value analysis",)
    patterns: Sequence[re.Pattern[str]] = ()
    required_slots: Sequence[str] = ()
    # {"topic": [...]} from the loaded corpus (titles and aliases), set by the host.
    vocabulary: Mapping[str, Sequence[str]] = field(default_factory=dict)
    training: Sequence[str] = (
        "what is {topic}",
        "what are {topic}",
        "what's {topic}",
        "explain {topic}",
        "explain {topic} to me",
        "can you explain {topic}",
        "define {topic}",
        "tell me about {topic}",
        "teach me {topic}",
        "teach me about {topic}",
        "help me understand {topic}",
        "what does {topic} mean",
        "how do i do {topic}",
        "how does {topic} work",
        "give me an example of {topic}",
        "what is the difference between {topic} and {topic}",
        "{topic} vs {topic}",
        "difference between {topic} and {topic}",
        "when should i use {topic}",
        "why is {topic} important",
        "{topic}",
        "how do i write a good bug report",
        "how should i report a defect",
        "how do i write a test plan",
        "how do i test an api",
        "how do i deal with flaky tests",
        "what makes a good test case",
        "what is a test oracle",
        "what is mutation testing",
        "explain the testing pyramid",
        "how do i choose test data",
        "how do i prioritise testing",
        "what should a bug report contain",
        "what is the purpose of a test plan",
        "how do i test accessibility",
        "how do i start load testing",
        "what techniques can i use to design tests",
        "which test design technique should i use",
        "i am new to qa where do i start",
        "interview question about testing",
    )

    def prompt_for(self, slot: str) -> str:
        return "What would you like to know about? For example: boundary value analysis."

    async def run(self, ctx: TurnContext, slots: Mapping[str, str]) -> SkillResult:
        question = slots.get(TEXT_SLOT) or slots.get(TOPIC, "")
        focus = ctx.state.focus.get(TOPIC)
        if TOPIC not in slots and focus and REFERENCE.search(question):
            # "give me an example of it" after a knowledge answer: "it" is the topic in focus.
            question = f"{focus['value']} {question}"
        hits = await searcher(ctx).search(question, limit=3)
        if not hits:
            return SkillResult(
                "I couldn't find that in the Knowledge base. Try other words, or browse the "
                "Knowledge page. I only answer from articles I have, so I won't guess."
            )
        top, rest = hits[0], hits[1:]
        lead = "" if top.match != "any" else "I didn't find an exact match. The closest is:\n\n"
        heading = top.title if top.heading == top.title else f"{top.title}: {top.heading}"
        body = trim(top.content).replace(HIGHLIGHT_START, "").replace(HIGHLIGHT_END, "")
        lines = [f"{lead}{heading}\n\n{body}\n\n{citation(top)}"]
        if rest:
            lines.append("Related: " + "; ".join(h.title for h in rest))
        return SkillResult("\n".join(lines), focus={TOPIC: {"value": top.title, "slug": top.slug}})
