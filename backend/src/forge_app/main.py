"""Composition root: the only module that wires platform, products and FORGE CORE together.

Run locally with:
    uv run uvicorn forge_app.main:create_app --factory --reload
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from starlette.routing import Route

from forge_app import __version__
from forge_app.activity import router as activity_router
from forge_app.agentlink import AgentHub, link_secret
from forge_app.api.agent import router as agent_router
from forge_app.api.defects import router as defects_router
from forge_app.api.documents import router as documents_router
from forge_app.api.flakiness import router as flakiness_router
from forge_app.api.learning import router as learning_router
from forge_app.api.playwright import router as playwright_router
from forge_app.api.reports import router as reports_router
from forge_app.api.techniques import router as techniques_router
from forge_app.api.test_runs import router as test_runs_router
from forge_app.api.testforge import router as testforge_router
from forge_app.api.transfer import router as transfer_router
from forge_app.assistant.engine import build_engine
from forge_app.assistant.router import router as assistant_router
from forge_app.connect import build_registry
from forge_app.connect import router as connect_router
from forge_app.knowledge import router as knowledge_router
from forge_app.knowledge import sync_knowledge
from forge_app.mcp_server import MCP_PATH, build_mcp
from forge_app.monitor.alerts import Recent
from forge_app.monitor.alerts import router as alerts_router
from forge_app.monitor.chats import MAX_UPLOAD_BYTES
from forge_app.monitor.clickup import ClickUpSync
from forge_app.monitor.inbox import InboxReader
from forge_app.monitor.phone import router as phone_router
from forge_app.monitor.poller import GitHubPoller
from forge_app.monitor.router import CHAT_UPLOAD_PATH
from forge_app.monitor.router import router as monitor_router
from forge_app.monitor.uploads import PhoneUploads
from forge_app.platform import health
from forge_app.platform.actors.external import router as external_router
from forge_app.platform.actors.router import router as actors_router
from forge_app.platform.auth.google import GoogleOidcClient
from forge_app.platform.auth.router import register_by_ip
from forge_app.platform.auth.router import router as auth_router
from forge_app.platform.bodylimit import BodyLimitMiddleware
from forge_app.platform.csrf import CsrfHeaderMiddleware
from forge_app.platform.db import create_engine, create_sessionmaker
from forge_app.platform.errors import register_error_handlers
from forge_app.platform.observability import RequestContextMiddleware, configure_logging
from forge_app.platform.security_headers import SecurityHeadersMiddleware
from forge_app.platform.workspaces.router import router as workspaces_router
from forge_app.runtime import build_planner, build_worker
from forge_app.runtime import router as runs_router
from forge_app.settings import Settings, get_settings

API_PREFIX = "/api/v1"


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        # One engine (and connection pool) per process, created at startup, closed at shutdown.
        engine = create_engine(settings.database_url, echo=settings.sql_echo)
        app.state.engine = engine
        app.state.sessionmaker = create_sessionmaker(engine)
        if settings.knowledge_sync_on_startup:
            await sync_knowledge(app.state.sessionmaker)
        worker = app.state.run_worker
        poller = app.state.github_poller
        if settings.run_worker_enabled:
            worker.start()
            poller.start()
            app.state.clickup.start()
            app.state.inbox.start()
        try:
            async with app.state.mcp.run():
                yield
        finally:
            await poller.stop()
            await app.state.inbox.stop()
            await app.state.phone_uploads.stop()
            await app.state.clickup.stop()
            await worker.stop()
            await engine.dispose()

    app = FastAPI(
        title="FORGE API",
        version=__version__,
        lifespan=lifespan,
        # Interactive docs only outside production; the schema itself stays available
        # because the frontend's typed client is generated from it.
        docs_url=None if settings.environment == "production" else "/api/docs",
        redoc_url=None,
        openapi_url=f"{API_PREFIX}/openapi.json",
    )
    app.state.settings = settings
    register_by_ip.limit = settings.register_limit_per_hour
    # Built (and the knowledge articles parsed) before serving, so a bad article fails fast.
    app.state.assistant = build_engine()
    app.state.planner = build_planner()
    app.state.run_worker = build_worker(app.state, app.state.planner)
    app.state.github_poller = GitHubPoller(app.state)
    app.state.clickup = ClickUpSync(app.state)
    app.state.inbox = InboxReader(app.state)
    app.state.phone_uploads = PhoneUploads(app.state)
    app.state.recent_alerts = Recent()
    app.state.capabilities = build_registry()
    app.state.mcp = build_mcp(app, app.state.capabilities)
    app.state.agent_hub = AgentHub(link_secret(settings))
    app.state.google_oidc = (
        GoogleOidcClient(
            client_id=settings.google_client_id,
            client_secret=settings.google_client_secret.get_secret_value(),
            redirect_uri=settings.google_redirect_uri,
        )
        if settings.google_enabled
        and settings.google_client_id
        and settings.google_client_secret is not None
        else None
    )

    # Added last runs first: the request id wraps everything, and security headers are added to
    # every response, including CSRF rejections and errors.
    # Chat exports with files are large. Only the owner's own PC accepts them.
    large = {CHAT_UPLOAD_PATH: MAX_UPLOAD_BYTES + 1024 * 1024} if settings.local_mode else {}
    app.add_middleware(BodyLimitMiddleware, larger=large)
    app.add_middleware(CsrfHeaderMiddleware)
    app.add_middleware(SecurityHeadersMiddleware, hsts=settings.environment == "production")
    app.add_middleware(RequestContextMiddleware)
    register_error_handlers(app)
    app.include_router(health.router, prefix=API_PREFIX)
    app.include_router(auth_router, prefix=API_PREFIX)
    app.include_router(workspaces_router, prefix=API_PREFIX)
    app.include_router(testforge_router, prefix=API_PREFIX)
    app.include_router(assistant_router, prefix=API_PREFIX)
    app.include_router(knowledge_router, prefix=API_PREFIX)
    app.include_router(techniques_router, prefix=API_PREFIX)
    app.include_router(runs_router, prefix=API_PREFIX)
    app.include_router(monitor_router, prefix=API_PREFIX)
    app.include_router(phone_router, prefix=API_PREFIX)
    app.include_router(alerts_router, prefix=API_PREFIX)
    app.include_router(activity_router, prefix=API_PREFIX)
    app.include_router(transfer_router, prefix=API_PREFIX)
    app.include_router(test_runs_router, prefix=API_PREFIX)
    app.include_router(defects_router, prefix=API_PREFIX)
    app.include_router(documents_router, prefix=API_PREFIX)
    app.include_router(playwright_router, prefix=API_PREFIX)
    app.include_router(learning_router, prefix=API_PREFIX)
    app.include_router(reports_router, prefix=API_PREFIX)
    app.include_router(flakiness_router, prefix=API_PREFIX)
    app.include_router(agent_router, prefix=API_PREFIX)
    app.include_router(actors_router, prefix=API_PREFIX)
    # Bearer-token API for LLM clients and agents (ADR 0040); has its own prefix.
    app.include_router(external_router)
    app.include_router(connect_router)
    # Forge as an MCP connector (ADR 0041) at /api/mcp: raw ASGI, outside the OpenAPI schema.
    app.router.routes.append(Route(MCP_PATH, app.state.mcp, methods=["GET", "POST", "DELETE"]))
    return app
