"""Conversation use cases. Conversations are private to their user inside a workspace.

Every query filters by workspace and user (repository rule); RLS checks the workspace again.
The engine is pure: this service loads context, runs one turn, then applies the effects.
"""

import uuid
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from forge_core.conversation.models import Conversation, Message, Preference
from forge_core.conversation.state import DialogueState
from forge_core.engine import (
    DeletePreference,
    Effect,
    Engine,
    SetPreference,
    StartRun,
    TurnContext,
    TurnEnv,
)
from forge_core.engine.pipeline import FALLBACK_INTENT
from forge_core.errors import InvalidError, NotFoundError
from forge_core.providers import ProviderError

MAX_MESSAGE = 4000

# Starts an agent run for a StartRun effect and returns a sentence for the reply.
type RunStarter = Callable[[str, Mapping[str, object]], Awaitable[str]]
TITLE_LENGTH = 60
HISTORY_TURNS = 10
MODEL_INTENT = "model.answer"
ANSWERED_BY = "model answered: "


@dataclass(frozen=True)
class ModelAnswer:
    text: str
    provider: str  # the connection's label, e.g. "Claude"
    model: str


# Asks the workspace's external model when FORGE's own engine has no answer. Returns None when
# no model is configured; raises ProviderError when the model fails. History is (role, text).
type ModelResponder = Callable[[str, Sequence[tuple[str, str]]], Awaitable[ModelAnswer | None]]


@dataclass(frozen=True)
class Exchange:
    user_message: Message
    reply: Message


async def _history(
    db: AsyncSession, workspace_id: uuid.UUID, conversation_id: uuid.UUID
) -> list[tuple[str, str]]:
    rows = await db.scalars(
        select(Message)
        .where(Message.workspace_id == workspace_id, Message.conversation_id == conversation_id)
        .order_by(Message.seq.desc())
        .limit(HISTORY_TURNS * 2)
    )
    return [(m.role, m.content) for m in reversed(list(rows))]


async def list_conversations(
    db: AsyncSession, workspace_id: uuid.UUID, user_id: uuid.UUID, limit: int = 50
) -> list[Conversation]:
    rows = await db.scalars(
        select(Conversation)
        .where(Conversation.workspace_id == workspace_id, Conversation.user_id == user_id)
        .order_by(Conversation.updated_at.desc(), Conversation.id)
        .limit(limit)
    )
    return list(rows)


async def create_conversation(
    db: AsyncSession, workspace_id: uuid.UUID, user_id: uuid.UUID
) -> Conversation:
    conversation = Conversation(
        workspace_id=workspace_id, user_id=user_id, state=DialogueState().to_json()
    )
    db.add(conversation)
    await db.commit()
    await db.refresh(conversation)
    return conversation


async def get_conversation(
    db: AsyncSession, workspace_id: uuid.UUID, user_id: uuid.UUID, conversation_id: uuid.UUID
) -> Conversation:
    conversation = await db.scalar(
        select(Conversation).where(
            Conversation.workspace_id == workspace_id,
            Conversation.user_id == user_id,
            Conversation.id == conversation_id,
        )
    )
    if conversation is None:
        raise NotFoundError("Conversation not found.")
    return conversation


async def list_messages(
    db: AsyncSession, workspace_id: uuid.UUID, conversation_id: uuid.UUID
) -> list[Message]:
    rows = await db.scalars(
        select(Message)
        .where(Message.workspace_id == workspace_id, Message.conversation_id == conversation_id)
        .order_by(Message.seq)
    )
    return list(rows)


async def delete_conversation(
    db: AsyncSession, workspace_id: uuid.UUID, user_id: uuid.UUID, conversation_id: uuid.UUID
) -> None:
    conversation = await get_conversation(db, workspace_id, user_id, conversation_id)
    await db.delete(conversation)
    await db.commit()


async def get_preferences(
    db: AsyncSession, workspace_id: uuid.UUID, user_id: uuid.UUID
) -> dict[str, str]:
    rows = await db.execute(
        select(Preference.key, Preference.value).where(
            Preference.workspace_id == workspace_id, Preference.user_id == user_id
        )
    )
    return {key: value for key, value in rows}


async def delete_preference(
    db: AsyncSession, workspace_id: uuid.UUID, user_id: uuid.UUID, key: str | None
) -> None:
    await _apply_effects(db, workspace_id, user_id, [DeletePreference(key)])
    await db.commit()


async def _apply_effects(
    db: AsyncSession, workspace_id: uuid.UUID, user_id: uuid.UUID, effects: Sequence[Effect]
) -> None:
    for effect in effects:
        match effect:
            case SetPreference(key=key, value=value):
                stmt = insert(Preference).values(
                    workspace_id=workspace_id, user_id=user_id, key=key, value=value
                )
                await db.execute(
                    stmt.on_conflict_do_update(
                        index_elements=["workspace_id", "user_id", "key"],
                        set_={"value": stmt.excluded.value, "updated_at": func.now()},
                    )
                )
            case StartRun():
                pass  # handled by send_message, which has the host's run starter
            case DeletePreference(key=key):
                query = delete(Preference).where(
                    Preference.workspace_id == workspace_id, Preference.user_id == user_id
                )
                if key is not None:
                    query = query.where(Preference.key == key)
                await db.execute(query)


async def send_message(
    db: AsyncSession,
    engine: Engine,
    *,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
    user_name: str,
    conversation_id: uuid.UUID,
    text: str,
    env: TurnEnv | None = None,
    start_run: RunStarter | None = None,
    model_responder: ModelResponder | None = None,
) -> Exchange:
    text = text.strip()
    if not text:
        raise InvalidError("Message is empty.")
    if len(text) > MAX_MESSAGE:
        raise InvalidError(f"Message is longer than {MAX_MESSAGE} characters.")

    # Lock the conversation row: two tabs sending at once must not interleave turns.
    conversation = await db.scalar(
        select(Conversation)
        .where(
            Conversation.workspace_id == workspace_id,
            Conversation.user_id == user_id,
            Conversation.id == conversation_id,
        )
        .with_for_update()
    )
    if conversation is None:
        raise NotFoundError("Conversation not found.")

    ctx = TurnContext(
        workspace_id=workspace_id,
        user_id=user_id,
        user_name=user_name,
        preferences=await get_preferences(db, workspace_id, user_id),
        state=DialogueState.from_json(conversation.state),
        skills=engine.skills,
        env=env or TurnEnv(),
    )
    result = await engine.respond(text, ctx)
    await _apply_effects(db, workspace_id, user_id, result.effects)
    reply_text = result.text
    for effect in result.effects:
        if isinstance(effect, StartRun):
            note = (
                await start_run(effect.task, effect.params)
                if start_run
                else "I can't start runs here."
            )
            reply_text = f"{reply_text}\n{note}"

    intent = result.understanding.intent
    trace = list(result.trace)
    if intent == FALLBACK_INTENT and model_responder is not None:
        history = await _history(db, workspace_id, conversation_id)
        try:
            answer = await model_responder(text, history)
        except ProviderError as exc:
            reply_text = f"{reply_text}\n\n(I also asked the connected model, but it failed: {exc})"
            trace.append(f"model failed: {str(exc)[:200]}")
        else:
            if answer is not None:
                # Honest attribution: the person sees which external model answered.
                reply_text = answer.text
                intent = MODEL_INTENT
                trace.append(f"{ANSWERED_BY}{answer.provider} ({answer.model})")

    last_seq = await db.scalar(
        select(func.coalesce(func.max(Message.seq), 0)).where(
            Message.workspace_id == workspace_id, Message.conversation_id == conversation_id
        )
    )
    seq = int(last_seq or 0)
    user_message = Message(
        workspace_id=workspace_id,
        conversation_id=conversation_id,
        seq=seq + 1,
        role="user",
        content=text,
    )
    reply = Message(
        workspace_id=workspace_id,
        conversation_id=conversation_id,
        seq=seq + 2,
        role="assistant",
        content=reply_text,
        intent=intent,
        confidence=result.understanding.confidence,
        trace=trace,
    )
    db.add_all([user_message, reply])
    if seq == 0:
        conversation.title = text[:TITLE_LENGTH]
    conversation.state = result.state.to_json()
    await db.commit()
    await db.refresh(user_message)
    await db.refresh(reply)
    return Exchange(user_message, reply)
