"""Bring-your-own-key model providers over HTTP (ADR 0021).

Owners add, edit, check and remove connections; every member can see which connections exist
(never the key, only its last four characters) and use the default one through the assistant.
A "try" endpoint sends one prompt, so a connection can be proven end to end.
"""

import uuid
from collections.abc import Sequence
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request, Response, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncSession

from forge_app import limits
from forge_app.platform.auth.dependencies import DbSession
from forge_app.platform.errors import NotFoundError
from forge_app.platform.workspaces.context import WorkspaceContext, WorkspaceCtx
from forge_app.settings import Settings
from forge_core.conversation.service import ModelAnswer, ModelResponder
from forge_core.errors import ForbiddenError
from forge_core.providers import CompletionRequest, Message, ProviderError
from forge_core.providers import service as providers
from forge_core.providers.catalog import KINDS
from forge_core.providers.service import ProviderSettings
from forge_core.secrets import SecretBox


def models_enabled(request: Request) -> bool:
    """Whether model connections are switched on (MODEL_PROVIDERS_ENABLED, off by default)."""
    settings: Settings = request.app.state.settings
    return settings.model_providers_enabled


def require_models(request: Request) -> None:
    if not models_enabled(request):
        raise NotFoundError("Model connections are switched off on this install.")


router = APIRouter(
    prefix="/w/{workspace_id}", tags=["providers"], dependencies=[Depends(require_models)]
)

SYSTEM_PROMPT = (
    "You are an external language model that the user connected to FORGE, a workspace for "
    "software testing and QA, with their own API key. FORGE's own engine couldn't answer this "
    "message, so it was passed to you. Answer helpfully and concisely, with a QA and software "
    "testing focus where relevant. You can't see or change the user's FORGE data, projects or "
    "test cases. If you are not sure, say so rather than guessing."
)
ANSWER_TOKENS = 800


def build_provider_settings(settings: Settings) -> ProviderSettings:
    key = settings.provider_keys_encryption_key
    return ProviderSettings(
        box=SecretBox.from_config(key.get_secret_value() if key else None),
        allow_private=settings.private_provider_urls_allowed,
    )


def get_provider_settings(request: Request) -> ProviderSettings:
    value: ProviderSettings = request.app.state.provider_settings
    return value


ProviderSettingsDep = Annotated[ProviderSettings, Depends(get_provider_settings)]


def _owner(ctx: WorkspaceContext) -> None:
    if not ctx.is_owner:
        raise ForbiddenError("Only workspace owners can manage model providers.")


def model_responder(
    db: AsyncSession, ctx: WorkspaceContext, settings: ProviderSettings
) -> ModelResponder:
    async def respond(text: str, history: Sequence[tuple[str, str]]) -> ModelAnswer | None:
        conn = await providers.default_connection(db, ctx.workspace_id)
        if conn is None:
            return None
        messages = [Message("system", SYSTEM_PROMPT)]
        messages += [
            Message("assistant" if role == "assistant" else "user", content)
            for role, content in history
        ]
        messages.append(Message("user", text))
        result = await providers.call_model(
            db,
            settings,
            conn,
            CompletionRequest(model=conn.model, messages=messages, max_tokens=ANSWER_TOKENS),
            user_id=ctx.user.id,
            purpose="assistant",
        )
        return ModelAnswer(text=result.text.strip() or "(empty answer)", provider=conn.label,
                           model=result.model)  # fmt: skip

    return respond


class KindRead(BaseModel):
    id: str
    label: str
    needs_key: bool
    base_url: str
    base_url_editable: bool
    example_model: str
    local: bool


class ConnectionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    kind: str
    label: str
    base_url: str
    model: str
    has_key: bool
    key_hint: str
    enabled: bool
    is_default: bool
    last_status: str | None
    last_error: str | None
    last_checked_at: datetime | None
    created_at: datetime


def _read(conn: Any) -> ConnectionRead:
    return ConnectionRead(
        id=conn.id,
        kind=conn.kind,
        label=conn.label,
        base_url=conn.base_url,
        model=conn.model,
        has_key=conn.encrypted_key is not None,
        key_hint=conn.key_hint,
        enabled=conn.enabled,
        is_default=conn.is_default,
        last_status=conn.last_status,
        last_error=conn.last_error,
        last_checked_at=conn.last_checked_at,
        created_at=conn.created_at,
    )


class ConnectionCreate(BaseModel):
    kind: str = Field(max_length=30)
    label: str = Field(min_length=1, max_length=80)
    model: str = Field(min_length=1, max_length=200)
    base_url: str | None = Field(default=None, max_length=500)
    api_key: str | None = Field(default=None, max_length=500)
    is_default: bool = False


class ConnectionUpdate(BaseModel):
    label: str | None = Field(default=None, min_length=1, max_length=80)
    model: str | None = Field(default=None, min_length=1, max_length=200)
    base_url: str | None = Field(default=None, max_length=500)
    api_key: str | None = Field(default=None, max_length=500, description='"" removes the key')
    enabled: bool | None = None
    is_default: bool | None = None


class CheckRead(BaseModel):
    connection: ConnectionRead
    models: list[str]


class ModelsPreview(BaseModel):
    """What the "Connect a model" form knows so far."""

    kind: str = Field(max_length=30)
    base_url: str | None = Field(default=None, max_length=500)
    api_key: str | None = Field(default=None, max_length=500)


class ModelOption(BaseModel):
    id: str
    label: str


class ModelsRead(BaseModel):
    ok: bool
    models: list[ModelOption]
    error: str | None = None


MAX_LISTED = 1000


class TryCreate(BaseModel):
    prompt: str = Field(min_length=1, max_length=2000)


class TryRead(BaseModel):
    ok: bool
    text: str
    model: str
    input_tokens: int
    output_tokens: int


class UsageRead(BaseModel):
    provider: str
    model: str
    calls: int
    failures: int
    input_tokens: int
    output_tokens: int


class ProvidersRead(BaseModel):
    can_manage: bool
    keys_can_be_saved: bool
    private_urls_allowed: bool
    connections: list[ConnectionRead]


@router.get("/providers/kinds", response_model=list[KindRead])
async def list_kinds(_: WorkspaceCtx) -> list[KindRead]:
    return [
        KindRead(
            id=k.id,
            label=k.label,
            needs_key=k.needs_key,
            base_url=k.base_url,
            base_url_editable=k.base_url_editable,
            example_model=k.example_model,
            local=k.local,
        )
        for k in KINDS.values()
    ]


@router.get("/providers", response_model=ProvidersRead)
async def list_connections(
    ctx: WorkspaceCtx, db: DbSession, settings: ProviderSettingsDep
) -> ProvidersRead:
    rows = await providers.list_connections(db, ctx.workspace_id)
    return ProvidersRead(
        can_manage=ctx.is_owner,
        keys_can_be_saved=settings.box is not None,
        private_urls_allowed=settings.allow_private,
        connections=[_read(c) for c in rows],
    )


@router.post("/providers", response_model=ConnectionRead, status_code=status.HTTP_201_CREATED)
async def create_connection(
    ctx: WorkspaceCtx, db: DbSession, settings: ProviderSettingsDep, body: ConnectionCreate
) -> ConnectionRead:
    _owner(ctx)
    conn = await providers.create_connection(
        db, settings, ctx.workspace_id, ctx.user.id, **body.model_dump()
    )
    return _read(conn)


@router.patch("/providers/{connection_id}", response_model=ConnectionRead)
async def update_connection(
    ctx: WorkspaceCtx,
    db: DbSession,
    settings: ProviderSettingsDep,
    connection_id: uuid.UUID,
    body: ConnectionUpdate,
) -> ConnectionRead:
    _owner(ctx)
    conn = await providers.update_connection(
        db, settings, ctx.workspace_id, connection_id, **body.model_dump(exclude_unset=True)
    )
    return _read(conn)


@router.delete("/providers/{connection_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_connection(ctx: WorkspaceCtx, db: DbSession, connection_id: uuid.UUID) -> Response:
    _owner(ctx)
    await providers.delete_connection(db, ctx.workspace_id, connection_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/providers/models", response_model=ModelsRead)
async def preview_models(
    ctx: WorkspaceCtx, settings: ProviderSettingsDep, body: ModelsPreview
) -> ModelsRead:
    """The provider's live model list, fetched by the server so the key never leaves it (owners
    only, rate limited like any model call). A refusal comes back as ok=false with the reason,
    so the form can fall back to typing a model id."""
    limits.model_calls_by_user.hit(str(ctx.user.id))
    _owner(ctx)
    try:
        models = await providers.preview_models(
            settings, kind=body.kind, base_url=body.base_url, api_key=body.api_key
        )
    except ProviderError as exc:
        # the adapter already replaced any echoed key with [key] before shortening the text
        return ModelsRead(ok=False, models=[], error=str(exc)[:300])
    return ModelsRead(
        ok=True,
        models=[ModelOption(id=m.id, label=m.display_name or m.id) for m in models[:MAX_LISTED]],
    )


@router.post("/providers/{connection_id}/check", response_model=CheckRead)
async def check_connection(
    ctx: WorkspaceCtx, db: DbSession, settings: ProviderSettingsDep, connection_id: uuid.UUID
) -> CheckRead:
    limits.model_calls_by_user.hit(str(ctx.user.id))
    _owner(ctx)
    conn, models = await providers.check_connection(db, settings, ctx.workspace_id, connection_id)
    return CheckRead(connection=_read(conn), models=[m.id for m in models][:500])


@router.post("/providers/{connection_id}/try", response_model=TryRead)
async def try_connection(
    ctx: WorkspaceCtx,
    db: DbSession,
    settings: ProviderSettingsDep,
    connection_id: uuid.UUID,
    body: TryCreate,
) -> TryRead:
    """Send one prompt through this connection (any member). Failures come back as ok=false
    with the provider's reason, and are logged in usage like any call."""
    limits.model_calls_by_user.hit(str(ctx.user.id))
    conn = await providers.get_connection(db, ctx.workspace_id, connection_id)
    request = CompletionRequest(
        model=conn.model, messages=[Message("user", body.prompt)], max_tokens=300
    )
    try:
        result = await providers.call_model(
            db, settings, conn, request, user_id=ctx.user.id, purpose="try"
        )
    except ProviderError as exc:
        await db.commit()
        return TryRead(ok=False, text=str(exc), model=conn.model, input_tokens=0, output_tokens=0)
    await db.commit()
    return TryRead(
        ok=True,
        text=result.text,
        model=result.model,
        input_tokens=result.usage.input_tokens,
        output_tokens=result.usage.output_tokens,
    )


@router.get("/providers/usage", response_model=list[UsageRead])
async def usage(ctx: WorkspaceCtx, db: DbSession) -> list[UsageRead]:
    """Calls and tokens per provider and model over the last 30 days."""
    return [
        UsageRead(**line.__dict__) for line in await providers.usage_summary(db, ctx.workspace_id)
    ]
