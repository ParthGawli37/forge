"""The assistant over HTTP: conversations, messages, remembered preferences."""

import uuid
from datetime import datetime

from fastapi import APIRouter, Request, status
from pydantic import BaseModel, ConfigDict, Field

from forge_app import limits
from forge_app.assistant.engine import EngineDep, build_env
from forge_app.platform.auth.dependencies import DbSession
from forge_app.platform.workspaces.context import WorkspaceCtx
from forge_app.providers import ProviderSettingsDep, model_responder, models_enabled
from forge_app.runtime import PlannerDep, WorkerDep, run_starter
from forge_core.conversation import service
from forge_core.conversation.service import MAX_MESSAGE

router = APIRouter(prefix="/w/{workspace_id}", tags=["assistant"])


class ConversationRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    title: str
    created_at: datetime
    updated_at: datetime


class MessageRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    role: str
    content: str
    intent: str | None
    confidence: float | None
    answered_by: str | None = None
    created_at: datetime


class ConversationDetail(ConversationRead):
    messages: list[MessageRead]


class MessageCreate(BaseModel):
    text: str = Field(min_length=1, max_length=MAX_MESSAGE)


class ExchangeRead(BaseModel):
    user_message: MessageRead
    reply: MessageRead


class PreferenceRead(BaseModel):
    key: str
    value: str


@router.get("/conversations", response_model=list[ConversationRead])
async def list_conversations(ctx: WorkspaceCtx, db: DbSession) -> list[ConversationRead]:
    rows = await service.list_conversations(db, ctx.workspace_id, ctx.user.id)
    return [ConversationRead.model_validate(c) for c in rows]


@router.post("/conversations", response_model=ConversationRead, status_code=status.HTTP_201_CREATED)
async def create_conversation(ctx: WorkspaceCtx, db: DbSession) -> ConversationRead:
    conversation = await service.create_conversation(db, ctx.workspace_id, ctx.user.id)
    return ConversationRead.model_validate(conversation)


@router.get("/conversations/{conversation_id}", response_model=ConversationDetail)
async def get_conversation(
    conversation_id: uuid.UUID, ctx: WorkspaceCtx, db: DbSession
) -> ConversationDetail:
    conversation = await service.get_conversation(
        db, ctx.workspace_id, ctx.user.id, conversation_id
    )
    messages = await service.list_messages(db, ctx.workspace_id, conversation.id)
    return ConversationDetail(
        **ConversationRead.model_validate(conversation).model_dump(),
        messages=[MessageRead.model_validate(m) for m in messages],
    )


@router.delete("/conversations/{conversation_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_conversation(conversation_id: uuid.UUID, ctx: WorkspaceCtx, db: DbSession) -> None:
    await service.delete_conversation(db, ctx.workspace_id, ctx.user.id, conversation_id)


@router.post(
    "/conversations/{conversation_id}/messages",
    response_model=ExchangeRead,
    status_code=status.HTTP_201_CREATED,
)
async def send_message(
    conversation_id: uuid.UUID,
    body: MessageCreate,
    ctx: WorkspaceCtx,
    db: DbSession,
    engine: EngineDep,
    planner: PlannerDep,
    worker: WorkerDep,
    provider_settings: ProviderSettingsDep,
    request: Request,
) -> ExchangeRead:
    limits.model_calls_by_user.hit(str(ctx.user.id))
    exchange = await service.send_message(
        db,
        engine,
        workspace_id=ctx.workspace_id,
        user_id=ctx.user.id,
        user_name=ctx.user.display_name,
        conversation_id=conversation_id,
        text=body.text,
        env=await build_env(db, ctx.workspace_id),
        start_run=run_starter(db, ctx, planner, worker),
        model_responder=(
            model_responder(db, ctx, provider_settings) if models_enabled(request) else None
        ),
    )
    return ExchangeRead(
        user_message=MessageRead.model_validate(exchange.user_message),
        reply=MessageRead.model_validate(exchange.reply),
    )


@router.get("/preferences", response_model=list[PreferenceRead])
async def list_preferences(ctx: WorkspaceCtx, db: DbSession) -> list[PreferenceRead]:
    prefs = await service.get_preferences(db, ctx.workspace_id, ctx.user.id)
    return [PreferenceRead(key=k, value=v) for k, v in sorted(prefs.items())]


@router.delete("/preferences/{key}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_preference(key: str, ctx: WorkspaceCtx, db: DbSession) -> None:
    await service.delete_preference(db, ctx.workspace_id, ctx.user.id, key)
