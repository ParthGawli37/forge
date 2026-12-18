"""Forge as a connector (ADR 0041): the capability registry served to outside actors.

The REST external API (``/api/ext/v1/capabilities``) and the MCP server (``/api/mcp``, see
``mcp_server.py``) both go through ``call_capability``: one policy check, one audit trail.
"""

from collections.abc import Mapping
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Body, Depends, Request
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from forge_app.platform.actors import service as actors
from forge_app.platform.actors.external import EXT_PREFIX, ActorContext, ActorCtx
from forge_app.platform.auth.dependencies import DbSession
from forge_core.capabilities import (
    Capability,
    CapabilityDenied,
    CapabilityRegistry,
    Grant,
    NeedsApproval,
    decide,
    invoke,
)
from forge_core.errors import DomainError
from forge_core.runtime import ToolEnv
from forge_core.runtime.service import audit
from testforge.capabilities import SESSION, testforge_capabilities

type Via = Literal["api", "mcp"]


def build_registry() -> CapabilityRegistry:
    return CapabilityRegistry(testforge_capabilities())


def get_registry(request: Request) -> CapabilityRegistry:
    registry: CapabilityRegistry = request.app.state.capabilities
    return registry


RegistryDep = Annotated[CapabilityRegistry, Depends(get_registry)]


async def call_capability(
    db: AsyncSession,
    ctx: ActorContext,
    registry: CapabilityRegistry,
    name: str,
    args: Mapping[str, Any] | None,
    via: Via,
) -> Mapping[str, Any]:
    """Run one capability for an actor: policy, arguments, the call, then the audit event."""
    workspace_id, user_id, actor_id = ctx.workspace_id, ctx.user.id, ctx.actor.id

    def record(action: str, extra: Mapping[str, Any] | None = None) -> None:
        audit(db, workspace_id, user_id, action, "actor", actor_id,
              {"capability": name[:80]} | dict(extra or {}), agent_actor_id=actor_id,
              via=via)  # fmt: skip

    try:
        capability = registry.get(name)
        grant = (await actors.grants(db, workspace_id, actor_id)).get(name)
        env = ToolEnv(workspace_id, user_id, {SESSION: db})
        result = await invoke(capability, env, args, grant)
    except (CapabilityDenied, NeedsApproval) as exc:  # refused before anything ran
        record("capability.refused", {"reason": exc.code})
        await db.commit()
        raise
    except DomainError as exc:  # unknown name, bad arguments, missing or foreign record
        record("capability.failed", {"reason": exc.code})
        await db.commit()
        raise
    record("capability.called")
    await db.commit()
    return result


class CapabilityRead(BaseModel):
    name: str
    title: str
    description: str
    effect: str
    input_schema: dict[str, Any]
    decision: Grant  # what happens when this actor calls it


def read_capability(capability: Capability, grant: Grant | None) -> CapabilityRead:
    return CapabilityRead(
        name=capability.name,
        title=capability.title,
        description=capability.description,
        effect=capability.effect,
        input_schema=dict(capability.input_schema),
        decision=decide(capability.effect, grant),
    )


class CapabilityResult(BaseModel):
    result: dict[str, Any]


router = APIRouter(prefix=EXT_PREFIX, tags=["external"])


@router.get("/capabilities", response_model=list[CapabilityRead])
async def list_capabilities(
    ctx: ActorCtx, db: DbSession, registry: RegistryDep
) -> list[CapabilityRead]:
    """Everything FORGE offers, with what this actor's call would do: allow, ask or deny."""
    grants = await actors.grants(db, ctx.workspace_id, ctx.actor.id)
    return [read_capability(c, grants.get(c.name)) for c in registry.all()]


@router.post("/capabilities/{name}", response_model=CapabilityResult)
async def run_capability(
    name: str,
    ctx: ActorCtx,
    db: DbSession,
    registry: RegistryDep,
    args: Annotated[dict[str, Any] | None, Body()] = None,
) -> CapabilityResult:
    """Call a capability with its arguments as the JSON body."""
    result = await call_capability(db, ctx, registry, name, args, "api")
    return CapabilityResult(result=dict(result))
