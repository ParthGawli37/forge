"""Owners manage actors and their tokens; every member can see which actors exist."""

import uuid
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Request, Response, status
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from forge_app.platform.actors import service
from forge_app.platform.actors.models import ActorKind, ActorToken
from forge_app.platform.auth.dependencies import DbSession
from forge_app.platform.workspaces.context import OwnerCtx, WorkspaceCtx
from forge_core.capabilities import Capability, CapabilityRegistry, Grant, decide

router = APIRouter(prefix="/w/{workspace_id}/actors", tags=["actors"])

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
Provider = Annotated[str, StringConstraints(strip_whitespace=True, max_length=40)]
Description = Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)]


class ActorCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: ActorKind
    name: Name
    provider: Provider = ""
    description: Description = ""


class ActorUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Name | None = None
    provider: Provider | None = None
    description: Description | None = None
    disabled: bool | None = None


class ActorRead(BaseModel):
    id: uuid.UUID
    kind: ActorKind
    name: str
    provider: str
    description: str
    responsible_user_id: uuid.UUID | None
    disabled: bool
    active_tokens: int
    last_used_at: datetime | None
    created_at: datetime

    @classmethod
    def of(cls, summary: service.ActorSummary) -> "ActorRead":
        a = summary.actor
        return cls(
            id=a.id,
            kind=ActorKind(a.kind),
            name=a.name,
            provider=a.provider,
            description=a.description,
            responsible_user_id=a.responsible_user_id,
            disabled=a.disabled_at is not None,
            active_tokens=summary.active_tokens,
            last_used_at=summary.last_used_at,
            created_at=a.created_at,
        )


class TokenCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Name
    # None means the token never expires; the Owner can revoke it at any time.
    expires_in_days: Literal[30, 90, 365] | None = 90


class TokenRead(BaseModel):
    id: uuid.UUID
    name: str
    prefix: str
    created_at: datetime
    expires_at: datetime | None
    last_used_at: datetime | None
    revoked: bool

    @classmethod
    def of(cls, t: ActorToken) -> "TokenRead":
        return cls(
            id=t.id,
            name=t.name,
            prefix=t.prefix,
            created_at=t.created_at,
            expires_at=t.expires_at,
            last_used_at=t.last_used_at,
            revoked=t.revoked_at is not None,
        )


class TokenIssued(TokenRead):
    token: str = Field(description="The secret. Shown once; FORGE keeps only its hash.")


async def _summary(db: DbSession, workspace_id: uuid.UUID, actor_id: uuid.UUID) -> ActorRead:
    for summary in await service.list_actors(db, workspace_id):
        if summary.actor.id == actor_id:
            return ActorRead.of(summary)
    raise AssertionError("actor vanished")  # pragma: no cover


@router.get("", response_model=list[ActorRead])
async def list_actors(ctx: WorkspaceCtx, db: DbSession) -> list[ActorRead]:
    return [ActorRead.of(s) for s in await service.list_actors(db, ctx.workspace_id)]


@router.post("", response_model=ActorRead, status_code=status.HTTP_201_CREATED)
async def create_actor(body: ActorCreate, ctx: OwnerCtx, db: DbSession) -> ActorRead:
    actor = await service.create_actor(
        db,
        ctx.workspace_id,
        by=ctx.user,
        kind=body.kind,
        name=body.name,
        provider=body.provider,
        description=body.description,
    )
    return await _summary(db, ctx.workspace_id, actor.id)


@router.patch("/{actor_id}", response_model=ActorRead)
async def update_actor(
    actor_id: uuid.UUID, body: ActorUpdate, ctx: OwnerCtx, db: DbSession
) -> ActorRead:
    await service.update_actor(
        db,
        ctx.workspace_id,
        actor_id,
        by=ctx.user,
        name=body.name,
        provider=body.provider,
        description=body.description,
        disabled=body.disabled,
    )
    return await _summary(db, ctx.workspace_id, actor_id)


@router.delete("/{actor_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_actor(actor_id: uuid.UUID, ctx: OwnerCtx, db: DbSession) -> Response:
    await service.delete_actor(db, ctx.workspace_id, actor_id, by=ctx.user)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/{actor_id}/tokens", response_model=list[TokenRead])
async def list_tokens(actor_id: uuid.UUID, ctx: OwnerCtx, db: DbSession) -> list[TokenRead]:
    return [TokenRead.of(t) for t in await service.list_tokens(db, ctx.workspace_id, actor_id)]


@router.post("/{actor_id}/tokens", response_model=TokenIssued, status_code=status.HTTP_201_CREATED)
async def issue_token(
    actor_id: uuid.UUID, body: TokenCreate, ctx: OwnerCtx, db: DbSession, response: Response
) -> TokenIssued:
    issued = await service.issue_token(
        db,
        ctx.workspace_id,
        actor_id,
        by=ctx.user,
        name=body.name,
        expires_in_days=body.expires_in_days,
    )
    response.headers["Cache-Control"] = "no-store"
    return TokenIssued(**TokenRead.of(issued.token).model_dump(), token=issued.secret)


@router.delete("/{actor_id}/tokens/{token_id}", status_code=status.HTTP_204_NO_CONTENT)
async def revoke_token(
    actor_id: uuid.UUID, token_id: uuid.UUID, ctx: OwnerCtx, db: DbSession
) -> Response:
    await service.revoke_token(db, ctx.workspace_id, actor_id, token_id, by=ctx.user)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ---------- permissions: allow / ask / deny per capability (ADR 0041) ----------


def _registry(request: Request) -> CapabilityRegistry:
    registry: CapabilityRegistry = request.app.state.capabilities
    return registry


class PermissionRead(BaseModel):
    capability: str
    title: str
    effect: str
    default: Grant  # what applies with no grant: set by the effect
    grant: Grant | None  # the Owner's choice, if any
    decision: Grant  # what a call does now


class PermissionUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    grant: Grant | None  # None: back to the default


def _permission(capability: Capability, grant: Grant | None) -> PermissionRead:
    return PermissionRead(
        capability=capability.name,
        title=capability.title,
        effect=capability.effect,
        default=decide(capability.effect, None),
        grant=grant,
        decision=decide(capability.effect, grant),
    )


@router.get("/{actor_id}/permissions", response_model=list[PermissionRead])
async def list_permissions(
    actor_id: uuid.UUID, ctx: OwnerCtx, db: DbSession, request: Request
) -> list[PermissionRead]:
    actor = await service.get_actor(db, ctx.workspace_id, actor_id)
    grants = await service.grants(db, ctx.workspace_id, actor.id)
    return [_permission(c, grants.get(c.name)) for c in _registry(request).all()]


@router.put("/{actor_id}/permissions/{capability}", response_model=PermissionRead)
async def set_permission(
    actor_id: uuid.UUID,
    capability: str,
    body: PermissionUpdate,
    ctx: OwnerCtx,
    db: DbSession,
    request: Request,
) -> PermissionRead:
    known = _registry(request).get(capability)
    await service.set_grant(db, ctx.workspace_id, actor_id, known.name, body.grant, by=ctx.user)
    return _permission(known, body.grant)
