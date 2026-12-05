from datetime import timedelta

from fastapi import APIRouter, Request, Response, status

from forge_app.platform.auth import service
from forge_app.platform.auth.dependencies import CurrentUser, DbSession
from forge_app.platform.auth.schemas import LoginRequest, MeRead, RegisterRequest, UserRead
from forge_app.platform.ratelimit import RateLimiter
from forge_app.platform.workspaces import repository as workspaces
from forge_app.platform.workspaces.schemas import WorkspaceRead
from forge_app.settings import Settings

router = APIRouter(prefix="/auth", tags=["auth"])

# Limits per process. Login is limited per client IP and per target email, so neither one
# attacker hitting many accounts nor many IPs hitting one account gets far.
login_by_ip = RateLimiter(limit=20, window_seconds=300)
login_by_email = RateLimiter(limit=10, window_seconds=900)
register_by_ip = RateLimiter(limit=10, window_seconds=3600)


def _client_ip(request: Request) -> str:
    # Direct peer address. Behind a reverse proxy this must read the proxy's forwarded header
    # from trusted proxies only (to be configured with hosting, see TECHNICAL_DEBT.md).
    return request.client.host if request.client else "unknown"


def _set_session_cookie(
    response: Response, settings: Settings, issued: service.IssuedSession
) -> None:
    response.set_cookie(
        key=settings.session_cookie_name,
        value=issued.token,
        max_age=settings.session_ttl_hours * 3600,
        httponly=True,  # JavaScript cannot read it, so XSS cannot steal it
        secure=settings.session_cookie_secure,
        samesite="lax",
        path="/",
    )


def _settings(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    return settings


@router.post("/register", response_model=UserRead, status_code=status.HTTP_201_CREATED)
async def register(
    body: RegisterRequest, request: Request, response: Response, db: DbSession
) -> UserRead:
    register_by_ip.hit(_client_ip(request))
    settings = _settings(request)
    issued = await service.register(
        db,
        email=body.email,
        password=body.password,
        display_name=body.display_name,
        ttl=timedelta(hours=settings.session_ttl_hours),
        user_agent=request.headers.get("user-agent"),
    )
    _set_session_cookie(response, settings, issued)
    return UserRead.model_validate(issued.user)


@router.post("/login", response_model=UserRead)
async def login(
    body: LoginRequest, request: Request, response: Response, db: DbSession
) -> UserRead:
    login_by_ip.hit(_client_ip(request))
    login_by_email.hit(body.email.strip().lower())
    settings = _settings(request)
    issued = await service.login(
        db,
        email=body.email,
        password=body.password,
        ttl=timedelta(hours=settings.session_ttl_hours),
        user_agent=request.headers.get("user-agent"),
    )
    _set_session_cookie(response, settings, issued)
    return UserRead.model_validate(issued.user)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(request: Request, response: Response, db: DbSession) -> None:
    settings = _settings(request)
    token = request.cookies.get(settings.session_cookie_name)
    if token:
        await service.logout(db, token)
    response.delete_cookie(
        settings.session_cookie_name,
        path="/",
        httponly=True,
        secure=settings.session_cookie_secure,
        samesite="lax",
    )


@router.get("/me", response_model=MeRead)
async def me(user: CurrentUser, db: DbSession) -> MeRead:
    rows = await workspaces.list_workspaces_for_user(db, user.id)
    return MeRead(
        id=user.id,
        email=user.email,
        display_name=user.display_name,
        workspaces=[WorkspaceRead(id=ws.id, name=ws.name, role=role) for ws, role in rows],
    )
