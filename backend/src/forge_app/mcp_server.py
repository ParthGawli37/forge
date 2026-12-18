"""The MCP server at ``/api/mcp`` (ADR 0041): Forge as a connector that Claude, GPT, Gemini CLI and
agents can work in. Stateless Streamable HTTP with JSON responses, built on the official MCP
SDK, which speaks both the 2026-07-28 single-exchange protocol and the earlier handshake.

Authentication is the actor's bearer token, exactly as on ``/api/ext/v1``. Every tool is a
capability from the registry, so the policy and the audit trail are the same as the REST API.
"""

import json
from contextlib import AbstractAsyncContextManager
from typing import Any

from fastapi import FastAPI
from mcp import types
from mcp.server.lowlevel import Server
from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
from mcp.server.transport_security import TransportSecuritySettings
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.types import Receive, Scope, Send

from forge_app.connect import call_capability
from forge_app.platform.actors import service as actors
from forge_app.platform.actors.external import ActorContext
from forge_app.platform.db import set_workspace
from forge_core.capabilities import CapabilityRegistry, decide
from forge_core.errors import DomainError

MCP_PATH = "/api/mcp"
INSTRUCTIONS = (
    "FORGE is a QA workspace: projects, test cases and defects (bugs). Start with list_projects,"
    " then list and read test cases and defects within a project. Ids are UUIDs."
)


def _bearer(headers: Any) -> str | None:
    scheme, _, secret = str(headers.get("authorization", "")).partition(" ")
    return secret.strip() if scheme.lower() == "bearer" and secret.strip() else None


async def _context(db: AsyncSession, request: Any) -> ActorContext:
    secret = _bearer(request.headers) if request is not None else None
    identity = await actors.resolve_token(db, secret) if secret else None
    if identity is None:  # the token was revoked between the HTTP check and this call
        raise PermissionError("The actor token is no longer valid.")
    await set_workspace(db, str(identity.actor.workspace_id))
    return ActorContext(identity.actor.workspace_id, identity.actor, identity.user)


def build_mcp(app: FastAPI, registry: CapabilityRegistry) -> "McpEndpoint":
    def sessions() -> async_sessionmaker[AsyncSession]:
        maker: async_sessionmaker[AsyncSession] = app.state.sessionmaker
        return maker

    async def list_tools(ctx: Any, params: Any) -> types.ListToolsResult:
        async with sessions()() as db:
            try:
                actor = await _context(db, ctx.request)
            except PermissionError:  # revoked since the HTTP check: offer nothing
                return types.ListToolsResult(tools=[])
            grants = await actors.grants(db, actor.workspace_id, actor.actor.id)
        tools = [
            types.Tool(
                name=c.name,
                title=c.title,
                description=c.description,
                input_schema=dict(c.input_schema),
                annotations=types.ToolAnnotations(
                    read_only_hint=c.effect == "read",
                    destructive_hint=c.effect == "write_final",
                    open_world_hint=c.effect == "external",
                ),
            )
            for c in registry.all()
            if decide(c.effect, grants.get(c.name)) != "deny"
        ]
        return types.ListToolsResult(tools=tools)

    async def call_tool(ctx: Any, params: types.CallToolRequestParams) -> types.CallToolResult:
        async with sessions()() as db:
            try:
                actor = await _context(db, ctx.request)
            except PermissionError as exc:  # revoked since the HTTP check: run nothing
                return types.CallToolResult(content=[types.TextContent(text=str(exc))],
                                            is_error=True)  # fmt: skip
            try:
                result = await call_capability(
                    db, actor, registry, params.name, params.arguments, "mcp"
                )
            except DomainError as exc:
                # Tool errors go back to the model as a result it can read and correct.
                return types.CallToolResult(
                    content=[types.TextContent(text=exc.message)], is_error=True
                )
        return types.CallToolResult(
            content=[types.TextContent(text=json.dumps(result, ensure_ascii=False))],
            structured_content=dict(result),
        )

    server: Server[Any] = Server(
        "forge",
        title="FORGE",
        instructions=INSTRUCTIONS,
        on_list_tools=list_tools,
        on_call_tool=call_tool,
    )
    manager = StreamableHTTPSessionManager(
        app=server,
        json_response=True,
        stateless=True,
        # Every request carries a bearer token a web page can't know, so the DNS-rebinding
        # check (Host and Origin allow-lists) adds nothing and would break proxies.
        security_settings=TransportSecuritySettings(enable_dns_rebinding_protection=False),
    )
    return McpEndpoint(app, manager)


class McpEndpoint:
    """ASGI app for ``/api/mcp``: refuses a missing or invalid token with 401 before the MCP SDK
    sees the request, then hands it over. ``run()`` belongs in the app's lifespan."""

    def __init__(self, app: FastAPI, manager: StreamableHTTPSessionManager) -> None:
        self.app = app
        self.manager = manager

    def run(self) -> AbstractAsyncContextManager[None]:
        return self.manager.run()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            return
        request = Request(scope)
        secret = _bearer(request.headers)
        sessionmaker: async_sessionmaker[AsyncSession] = self.app.state.sessionmaker
        async with sessionmaker() as db:
            identity = await actors.resolve_token(db, secret) if secret else None
        if identity is None:
            response = JSONResponse(
                {"error": {"code": "unauthorized", "message": "A valid actor token is required."}},
                status_code=401,
                headers={"WWW-Authenticate": "Bearer"},
            )
            await response(scope, receive, send)
            return
        await self.manager.handle_request(scope, receive, send)
