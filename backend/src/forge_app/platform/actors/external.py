"""The external API (``/api/ext/v1``) for LLM clients and agents, authenticated by an actor's
bearer token instead of a session cookie (ADR 0040).

Requests act inside the token's workspace on behalf of the actor's responsible person, with a
Member's rights at most: an actor can never act as an Owner.
"""

import uuid
from dataclasses import dataclass
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel

from forge_app.platform.actors import service
from forge_app.platform.actors.models import Actor, ActorKind
from forge_app.platform.auth.dependencies import DbSession
from forge_app.platform.auth.models import User
from forge_app.platform.db import set_workspace
from forge_app.platform.workspaces.models import Role, Workspace

EXT_PREFIX = "/api/ext/v1"
_UNAUTHORIZED = HTTPException(
    status.HTTP_401_UNAUTHORIZED,
    "A valid actor token is required.",
    headers={"WWW-Authenticate": "Bearer"},
)


@dataclass(frozen=True)
class ActorContext:
    workspace_id: uuid.UUID
    actor: Actor
    user: User  # acts on behalf of this person
    role: Role = Role.MEMBER  # never Owner, whatever the responsible person's role is


async def actor_context(request: Request, db: DbSession) -> ActorContext:
    scheme, _, secret = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() != "bearer" or not secret:
        raise _UNAUTHORIZED
    identity = await service.resolve_token(db, secret.strip())
    if identity is None:
        raise _UNAUTHORIZED
    await set_workspace(db, str(identity.actor.workspace_id))
    return ActorContext(identity.actor.workspace_id, identity.actor, identity.user)


ActorCtx = Annotated[ActorContext, Depends(actor_context)]

router = APIRouter(prefix=EXT_PREFIX, tags=["external"])


class ActorIdentity(BaseModel):
    id: uuid.UUID
    kind: ActorKind
    name: str
    provider: str


class WorkspaceRef(BaseModel):
    id: uuid.UUID
    name: str


class PersonRef(BaseModel):
    user_id: uuid.UUID
    display_name: str


class Me(BaseModel):
    actor: ActorIdentity
    workspace: WorkspaceRef
    on_behalf_of: PersonRef
    role: Role


@router.get("/me", response_model=Me)
async def me(ctx: ActorCtx, db: DbSession) -> Me:
    """Who this token speaks for: the actor, its workspace and the person responsible."""
    workspace = await db.get(Workspace, ctx.workspace_id)
    if workspace is None:  # pragma: no cover (the token's foreign key cascades)
        raise _UNAUTHORIZED
    return Me(
        actor=ActorIdentity(
            id=ctx.actor.id,
            kind=ActorKind(ctx.actor.kind),
            name=ctx.actor.name,
            provider=ctx.actor.provider,
        ),
        workspace=WorkspaceRef(id=workspace.id, name=workspace.name),
        on_behalf_of=PersonRef(user_id=ctx.user.id, display_name=ctx.user.display_name),
        role=ctx.role,
    )
