import ipaddress
import logging
import secrets
import uuid
from datetime import timedelta
from typing import Literal
from urllib.parse import urlencode

from fastapi import APIRouter, Query, Request, Response, status
from fastapi.responses import RedirectResponse

from forge_app.platform.auth import repository, service
from forge_app.platform.auth.dependencies import CurrentUser, DbSession
from forge_app.platform.auth.google import GoogleAuthError, GoogleOidcClient
from forge_app.platform.auth.schemas import (
    LoginRequest,
    MeRead,
    MethodsRead,
    RegisterRequest,
    UserRead,
)
from forge_app.platform.errors import AppError, NotFoundError
from forge_app.platform.ratelimit import RateLimiter
from forge_app.platform.workspaces import repository as workspaces
from forge_app.platform.workspaces.schemas import WorkspaceRead
from forge_app.settings import Settings

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/auth", tags=["auth"])

# The raw OAuth state lives in this cookie, sent only to the Google endpoints.
OAUTH_STATE_COOKIE = "forge_oauth_state"
OAUTH_COOKIE_PATH = "/api/v1/auth/google"
LOCALHOST_NAMES = frozenset({"localhost", "127.0.0.1", "[::1]"})


class PasswordAuthDisabledError(AppError):
    status_code = status.HTTP_403_FORBIDDEN
    code = "password_auth_disabled"


class LocalModeRefusedError(AppError):
    status_code = status.HTTP_403_FORBIDDEN
    code = "local_mode_refused"


# Limits per process. Login is limited per client IP and per target email, so neither one
# attacker hitting many accounts nor many IPs hitting one account gets far.
login_by_ip = RateLimiter(limit=20, window_seconds=300)
login_by_email = RateLimiter(limit=10, window_seconds=900)
register_by_ip = RateLimiter(limit=10, window_seconds=3600)
google_by_ip = RateLimiter(limit=30, window_seconds=300)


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
    settings = _settings(request)
    if not settings.password_auth_enabled:
        raise PasswordAuthDisabledError("Email and password sign-up is turned off here.")
    register_by_ip.hit(_client_ip(request))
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
    settings = _settings(request)
    if not settings.password_auth_enabled:
        raise PasswordAuthDisabledError("Email and password sign-in is turned off here.")
    login_by_ip.hit(_client_ip(request))
    login_by_email.hit(body.email.strip().lower())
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
    methods = (["password"] if user.password_hash is not None else []) + (
        await repository.list_identity_providers(db, user.id)
    )
    return MeRead(
        id=user.id,
        email=user.email,
        display_name=user.display_name,
        sign_in_methods=methods,
        workspaces=[WorkspaceRead.of(ws, role) for ws, role in rows],
    )


@router.get("/methods", response_model=MethodsRead)
async def methods(request: Request) -> MethodsRead:
    """Which sign-in methods this install offers, so the login page shows only those."""
    settings = _settings(request)
    return MethodsRead(
        password=settings.password_auth_enabled,
        google=settings.google_enabled,
        local=settings.local_mode,
        models=settings.model_providers_enabled,
    )


# ---------- Sign in with Google ----------


def safe_next_path(value: str | None) -> str:
    """Only same-site absolute paths: no scheme, no host, no "//evil" (open redirect)."""
    if (
        not value
        or len(value) > 512
        or not value.startswith("/")
        or value.startswith(("//", "/\\"))
        or "\\" in value
        or any(ord(ch) < 0x20 for ch in value)
    ):
        return "/"
    return value


def _google_client(request: Request) -> GoogleOidcClient:
    client: GoogleOidcClient | None = getattr(request.app.state, "google_oidc", None)
    if client is None or not _settings(request).google_enabled:
        raise NotFoundError("Sign in with Google is not set up here.")
    return client


def _redirect(location: str, settings: Settings) -> RedirectResponse:
    response = RedirectResponse(location, status_code=status.HTTP_302_FOUND)
    response.delete_cookie(
        OAUTH_STATE_COOKIE,
        path=OAUTH_COOKIE_PATH,
        httponly=True,
        secure=settings.session_cookie_secure,
        samesite="lax",
    )
    return response


def _with_query(path: str, **params: str) -> str:
    return f"{path}?{urlencode(params)}"


@router.get("/google/start", response_class=RedirectResponse, status_code=302)
async def google_start(
    request: Request,
    db: DbSession,
    next: str | None = Query(default=None, max_length=512),
    intent: Literal["sign_in", "link"] = "sign_in",
) -> RedirectResponse:
    """Send the browser to Google. ``intent=link`` connects Google to the signed-in user."""
    client = _google_client(request)
    settings = _settings(request)
    google_by_ip.hit(_client_ip(request))
    link_user_id: uuid.UUID | None = None
    if intent == "link":
        token = request.cookies.get(settings.session_cookie_name)
        user = await service.resolve_session(db, token) if token else None
        if user is None:
            return _redirect(_with_query("/login", error="signed_out"), settings)
        link_user_id = user.id
    pending = await service.start_google(
        db, next_path=safe_next_path(next), link_user_id=link_user_id
    )
    response = RedirectResponse(
        client.authorization_url(
            state=pending.state, nonce=pending.nonce, challenge=pending.challenge
        ),
        status_code=status.HTTP_302_FOUND,
    )
    # Binds the flow to this browser: a callback carrying someone else's state is refused,
    # which stops login CSRF (an attacker signing a victim into the attacker's account).
    response.set_cookie(
        OAUTH_STATE_COOKIE,
        pending.state,
        max_age=int(service.OAUTH_STATE_TTL.total_seconds()),
        httponly=True,
        secure=settings.session_cookie_secure,
        samesite="lax",  # sent on the top-level redirect back from accounts.google.com
        path=OAUTH_COOKIE_PATH,
    )
    return response


@router.get("/google/callback", response_class=RedirectResponse, status_code=302)
async def google_callback(
    request: Request,
    db: DbSession,
    code: str | None = Query(default=None, max_length=2048),
    state: str | None = Query(default=None, max_length=256),
    error: str | None = Query(default=None, max_length=256),
) -> RedirectResponse:
    """Google sends the browser back here. Always answers with a redirect into the app."""
    client = _google_client(request)
    settings = _settings(request)
    google_by_ip.hit(_client_ip(request))
    cookie_state = request.cookies.get(OAUTH_STATE_COOKIE)
    link_mode = False
    try:
        if not state or not cookie_state or not secrets.compare_digest(state, cookie_state):
            raise GoogleAuthError("google_state", "state missing or not bound to this browser")
        pending = await service.consume_google_state(db, state)
        link_mode = pending.link_user_id is not None
        if error:
            # access_denied when the user pressed Cancel; anything else is Google's problem.
            code_name = "google_cancelled" if error == "access_denied" else "google_failed"
            raise GoogleAuthError(code_name, "Google returned an error")
        if not code:
            raise GoogleAuthError("google_failed", "no authorization code")
        id_token = await client.exchange_code(code=code, code_verifier=pending.code_verifier)
        identity = await client.verify_id_token(id_token, nonce=pending.nonce)
        if pending.link_user_id is not None:
            await service.link_google(db, pending.link_user_id, identity)
            return _redirect(_with_query("/account", google="linked"), settings)
        issued = await service.sign_in_with_google(
            db,
            identity,
            ttl=timedelta(hours=settings.session_ttl_hours),
            user_agent=request.headers.get("user-agent"),
        )
    except GoogleAuthError as exc:
        logger.warning("google_sign_in_refused", extra={"code": exc.code, "reason": str(exc)})
        return _redirect(
            _with_query("/account" if link_mode else "/login", error=exc.code), settings
        )
    response = _redirect(pending.next_path, settings)
    _set_session_cookie(response, settings, issued)
    return response


# ---------- Single-user local mode ----------


def _is_local_request(request: Request) -> bool:
    """Loopback or private-network client, asking for a localhost host name.

    Docker port mapping makes the browser on the same computer appear as a private bridge
    address, so private ranges are allowed; a public client never is. The Host check stops a
    LAN visitor typing the machine's address, though anyone on the network could still forge
    it: local mode is for a computer whose port is not exposed (DEPLOYMENT_GUIDE.md).
    """
    host = (request.headers.get("host") or "").lower()
    hostname = host.rsplit(":", 1)[0] if not host.startswith("[") else host.split("]")[0] + "]"
    if hostname not in LOCALHOST_NAMES:
        return False
    try:
        address = ipaddress.ip_address(_client_ip(request))
    except ValueError:
        return False
    return address.is_loopback or address.is_private


@router.post("/local", response_model=UserRead)
async def local_sign_in(request: Request, response: Response, db: DbSession) -> UserRead:
    """Local mode: sign in as this install's owner with no credentials."""
    settings = _settings(request)
    if not settings.local_mode:
        raise NotFoundError("Local mode is off.")
    if not _is_local_request(request):
        raise LocalModeRefusedError("Local mode works only from this computer (localhost).")
    issued = await service.sign_in_local_owner(
        db,
        owner_name=settings.local_owner_name,
        ttl=timedelta(hours=settings.session_ttl_hours),
        user_agent=request.headers.get("user-agent"),
    )
    _set_session_cookie(response, settings, issued)
    return UserRead.model_validate(issued.user)
