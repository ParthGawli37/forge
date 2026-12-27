"""The link to forge-agent, the helper on the tester's computer, over HTTP.

Two audiences:
- the browser (session cookie, workspace routes): connection status, pairing token, start jobs
  and read their results;
- forge-agent itself (``Authorization: Bearer fga1...``): say hello with what it can drive,
  long-poll for jobs, post results.
"""

from __future__ import annotations

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field

from forge_app.agent_tools import ARGS
from forge_app.agentlink import AgentHub, make_token, read_token
from forge_app.platform.workspaces.context import WorkspaceCtx
from forge_core.errors import ForbiddenError, InvalidError, NotFoundError

router = APIRouter(tags=["agent"])


def get_hub(request: Request) -> AgentHub:
    hub: AgentHub = request.app.state.agent_hub
    return hub


HubDep = Annotated[AgentHub, Depends(get_hub)]


def _agent_view(hub: AgentHub, workspace_id: uuid.UUID) -> dict[str, Any]:
    link = hub.link(workspace_id)
    return {"connected": link.connected, "inventory": link.inventory if link.connected else {}}


# ---- the browser side -------------------------------------------------------------------


class AgentStatus(BaseModel):
    connected: bool
    inventory: dict[str, Any]


class AgentToken(BaseModel):
    token: str
    command: str


class JobCreate(BaseModel):
    tool: str
    args: dict[str, Any] = Field(default_factory=dict)


class JobRead(BaseModel):
    id: str
    tool: str
    status: str
    result: dict[str, Any] | None = None


@router.get("/w/{workspace_id}/agent", response_model=AgentStatus)
async def agent_status(ctx: WorkspaceCtx, hub: HubDep) -> AgentStatus:
    return AgentStatus(**_agent_view(hub, ctx.workspace_id))


@router.get("/w/{workspace_id}/agent/token", response_model=AgentToken)
async def agent_token(ctx: WorkspaceCtx, hub: HubDep, request: Request) -> AgentToken:
    if not ctx.is_owner:
        raise ForbiddenError("Only workspace owners can connect a computer.")
    token = make_token(hub.secret, ctx.workspace_id)
    server = str(request.base_url).rstrip("/")
    forwarded = request.headers.get("x-forwarded-host")
    if forwarded:
        proto = request.headers.get("x-forwarded-proto", "http")
        server = f"{proto}://{forwarded}"
    return AgentToken(token=token, command=f"forge-agent connect --server {server} --token {token}")


@router.post("/w/{workspace_id}/agent/jobs", response_model=JobRead, status_code=201)
async def start_job(ctx: WorkspaceCtx, hub: HubDep, body: JobCreate) -> JobRead:
    if not ctx.is_owner:  # the paired computer is the owner's own machine
        raise ForbiddenError("Only workspace owners can drive the connected computer.")
    if body.tool not in ARGS:
        raise InvalidError(f"Unknown agent tool {body.tool!r}.")
    if not hub.link(ctx.workspace_id).connected:
        raise InvalidError("The FORGE agent on your computer is not connected.")
    try:
        args = ARGS[body.tool].model_validate(body.args).model_dump(exclude_none=True)
    except ValueError as exc:
        raise InvalidError(str(exc).splitlines()[0][:300]) from None
    job = hub.submit(ctx.workspace_id, body.tool, args)
    return JobRead(id=job.id, tool=job.kind, status=job.status)


@router.get("/w/{workspace_id}/agent/jobs/{job_id}", response_model=JobRead)
async def read_job(ctx: WorkspaceCtx, hub: HubDep, job_id: str) -> JobRead:
    job = hub.get(ctx.workspace_id, job_id)
    if job is None:
        raise NotFoundError("No such job.")
    return JobRead(id=job.id, tool=job.kind, status=job.status, result=job.result)


# ---- the agent side ---------------------------------------------------------------------


def agent_workspace(
    hub: HubDep, authorization: Annotated[str | None, Header()] = None
) -> uuid.UUID:
    token = (authorization or "").removeprefix("Bearer ").strip()
    workspace_id = read_token(hub.secret, token) if token else None
    if workspace_id is None:
        raise HTTPException(status_code=401, detail="Invalid or missing agent token.")
    return workspace_id


AgentWorkspace = Annotated[uuid.UUID, Depends(agent_workspace)]


class Hello(BaseModel):
    inventory: dict[str, Any]


class HelloRead(BaseModel):
    workspace_id: uuid.UUID


class NextJob(BaseModel):
    job: JobRead | None = None
    args: dict[str, Any] = Field(default_factory=dict)


class JobResult(BaseModel):
    ok: bool
    result: dict[str, Any]


@router.post("/agent/hello", response_model=HelloRead)
async def agent_hello(workspace_id: AgentWorkspace, hub: HubDep, body: Hello) -> HelloRead:
    hub.hello(workspace_id, body.inventory)
    return HelloRead(workspace_id=workspace_id)


@router.get("/agent/next", response_model=NextJob)
async def agent_next(
    workspace_id: AgentWorkspace, hub: HubDep, wait: Annotated[float, Query(ge=0, le=30)] = 25
) -> NextJob:
    job = await hub.next_job(workspace_id, wait)
    if job is None:
        return NextJob()
    return NextJob(job=JobRead(id=job.id, tool=job.kind, status=job.status), args=job.args)


@router.post("/agent/jobs/{job_id}", status_code=204)
async def agent_result(
    workspace_id: AgentWorkspace, hub: HubDep, job_id: str, body: JobResult
) -> Response:
    if not hub.finish(workspace_id, job_id, body.ok, body.result):
        raise NotFoundError("No such running job.")
    return Response(status_code=204)
