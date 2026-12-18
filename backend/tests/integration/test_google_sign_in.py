"""Sign in with Google and local mode, through the real app and database, with a fake Google."""

from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from forge_app.platform.auth.models import OAuthState, User, UserIdentity
from forge_app.platform.csrf import CSRF_HEADER
from forge_app.settings import Settings
from tests.fake_google import CLIENT_ID, CLIENT_SECRET, FakeGoogle
from tests.integration.conftest import make_client
from tests.integration.helpers import PASSWORD, register_actor

pytestmark = [pytest.mark.anyio, pytest.mark.integration]

START = "/api/v1/auth/google/start"
CALLBACK = "/api/v1/auth/google/callback"


@pytest.fixture
def settings() -> Settings:
    return Settings(  # type: ignore[call-arg]
        environment="test",
        session_cookie_secure=False,
        google_client_id=CLIENT_ID,
        google_client_secret=CLIENT_SECRET,  # type: ignore[arg-type]
        public_base_url="http://test",
        run_worker_enabled=False,
    )


@pytest.fixture
def google() -> FakeGoogle:
    return FakeGoogle()


@pytest.fixture
async def app_with_google(app: FastAPI, google: FakeGoogle) -> FastAPI:
    app.state.google_oidc = google.client()
    return app


@pytest.fixture
async def browser(app_with_google: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    async with make_client(app_with_google) as client:
        yield client


@dataclass
class Started:
    state: str
    location: str


async def start(browser: httpx.AsyncClient, google: FakeGoogle, **params: str) -> Started:
    response = await browser.get(START, params=params)
    assert response.status_code == 302, response.text
    location = response.headers["location"]
    assert location.startswith("https://accounts.google.com/")
    query = {k: v[0] for k, v in parse_qs(urlsplit(location).query).items()}
    # What Google would remember from the authorization request.
    google.nonce = query["nonce"]
    google.expected_challenge = query["code_challenge"]
    return Started(state=query["state"], location=location)


async def callback(browser: httpx.AsyncClient, **params: str) -> httpx.Response:
    response = await browser.get(CALLBACK, params=params)
    assert response.status_code == 302, response.text
    return response


async def sign_in(browser: httpx.AsyncClient, google: FakeGoogle, **params: str) -> httpx.Response:
    started = await start(browser, google, **params)
    return await callback(browser, code="auth-code", state=started.state)


def redirect_target(response: httpx.Response) -> tuple[str, dict[str, str]]:
    parts = urlsplit(response.headers["location"])
    return parts.path, {k: v[0] for k, v in parse_qs(parts.query).items()}


async def count(db: AsyncSession, model: type[User] | type[UserIdentity]) -> int:
    return int(await db.scalar(select(func.count()).select_from(model)) or 0)


# ---------- configuration ----------


async def test_methods_report_what_this_install_offers(browser: httpx.AsyncClient) -> None:
    response = await browser.get("/api/v1/auth/methods")
    assert response.json() == {"password": True, "google": True, "local": False, "models": False}


async def test_google_endpoints_are_absent_when_not_configured(app: FastAPI) -> None:
    # The default fixture app has no Google settings.
    app.state.settings = Settings(environment="test", session_cookie_secure=False)  # type: ignore[call-arg]
    async with make_client(app) as client:
        assert (await client.get("/api/v1/auth/methods")).json()["google"] is False
        assert (await client.get(START)).status_code == 404
        assert (await client.get(CALLBACK, params={"code": "c", "state": "s"})).status_code == 404


# ---------- the happy path ----------


async def test_first_sign_in_creates_an_account_with_a_workspace(
    browser: httpx.AsyncClient, google: FakeGoogle, db: AsyncSession
) -> None:
    started = await start(browser, google, next="/learn")
    state_cookie = browser.cookies.get("forge_oauth_state")
    assert state_cookie == started.state

    response = await callback(browser, code="auth-code", state=started.state)

    assert redirect_target(response) == ("/learn", {})
    set_cookie = response.headers.get_list("set-cookie")
    assert any(c.startswith("forge_session=") and "HttpOnly" in c for c in set_cookie)
    assert any(c.startswith("forge_oauth_state=") and "Max-Age=0" in c for c in set_cookie)
    me = (await browser.get("/api/v1/auth/me")).json()
    assert me["email"] == "grace@gmail.com"
    assert me["display_name"] == "Grace Hopper"
    assert me["sign_in_methods"] == ["google"]
    assert me["workspaces"][0]["name"] == "Grace Hopper's workspace"
    user = await db.scalar(select(User).where(User.email == "grace@gmail.com"))
    assert user is not None and user.password_hash is None
    # The server sent the PKCE verifier matching the challenge and its client secret.
    assert google.token_requests[0]["client_secret"] == CLIENT_SECRET
    assert google.token_requests[0]["redirect_uri"] == "http://test/api/v1/auth/google/callback"
    # The pending sign-in is gone: one use only.
    assert await db.scalar(select(func.count()).select_from(OAuthState)) == 0


async def test_returning_user_is_matched_by_google_id_not_email(
    app_with_google: FastAPI, google: FakeGoogle, db: AsyncSession
) -> None:
    async with make_client(app_with_google) as first:
        await sign_in(first, google)
        user_id = (await first.get("/api/v1/auth/me")).json()["id"]

    google.email = "grace.hopper@navy.mil"  # changed their Google email
    async with make_client(app_with_google) as second:
        response = await sign_in(second, google)
        assert redirect_target(response) == ("/", {})
        assert (await second.get("/api/v1/auth/me")).json()["id"] == user_id
    assert await count(db, User) == 1
    identity = await db.scalar(select(UserIdentity))
    assert identity is not None and identity.email == "grace.hopper@navy.mil"


async def test_a_google_only_account_has_no_password_to_guess(
    browser: httpx.AsyncClient, google: FakeGoogle, app_with_google: FastAPI
) -> None:
    await sign_in(browser, google)
    async with make_client(app_with_google) as attacker:
        response = await attacker.post(
            "/api/v1/auth/login", json={"email": "grace@gmail.com", "password": "anything at all"}
        )
    assert response.status_code == 401


# ---------- state, CSRF and replay ----------


async def test_a_callback_without_the_browser_cookie_is_refused(
    app_with_google: FastAPI, google: FakeGoogle, db: AsyncSession
) -> None:
    """Login CSRF: an attacker starts a sign-in and sends the victim the callback link."""
    async with make_client(app_with_google) as attacker:
        started = await start(attacker, google)
    async with make_client(app_with_google) as victim:
        response = await callback(victim, code="auth-code", state=started.state)
        assert redirect_target(response) == ("/login", {"error": "google_state"})
        assert "forge_session" not in victim.cookies
    assert google.token_requests == []
    assert await count(db, User) == 0


async def test_a_state_that_does_not_match_the_cookie_is_refused(
    browser: httpx.AsyncClient, google: FakeGoogle
) -> None:
    await start(browser, google)
    response = await callback(browser, code="auth-code", state="forged-state")
    assert redirect_target(response) == ("/login", {"error": "google_state"})
    assert google.token_requests == []


async def test_a_callback_cannot_be_replayed(
    browser: httpx.AsyncClient, google: FakeGoogle
) -> None:
    started = await start(browser, google)
    await callback(browser, code="auth-code", state=started.state)
    browser.cookies.set("forge_oauth_state", started.state, path="/api/v1/auth/google")

    response = await callback(browser, code="auth-code", state=started.state)

    assert redirect_target(response) == ("/login", {"error": "google_state"})
    assert len(google.token_requests) == 1


async def test_an_expired_sign_in_is_refused(
    browser: httpx.AsyncClient, google: FakeGoogle, db: AsyncSession
) -> None:
    started = await start(browser, google)
    await db.execute(update(OAuthState).values(expires_at=datetime.now(UTC) - timedelta(seconds=1)))
    await db.commit()
    response = await callback(browser, code="auth-code", state=started.state)
    assert redirect_target(response) == ("/login", {"error": "google_state"})


async def test_pressing_cancel_on_google_returns_to_login(
    browser: httpx.AsyncClient, google: FakeGoogle, db: AsyncSession
) -> None:
    started = await start(browser, google)
    response = await callback(browser, error="access_denied", state=started.state)
    assert redirect_target(response) == ("/login", {"error": "google_cancelled"})
    assert await db.scalar(select(func.count()).select_from(OAuthState)) == 0


@pytest.mark.parametrize("next_value", ["//evil.example.com", "https://evil.example.com/x"])
async def test_next_cannot_redirect_off_site(
    browser: httpx.AsyncClient, google: FakeGoogle, next_value: str
) -> None:
    response = await sign_in(browser, google, next=next_value)
    assert redirect_target(response) == ("/", {})


# ---------- refusals ----------


async def test_an_unverified_google_email_is_refused(
    browser: httpx.AsyncClient, google: FakeGoogle, db: AsyncSession
) -> None:
    google.email_verified = False
    response = await sign_in(browser, google)
    assert redirect_target(response) == ("/login", {"error": "google_email_unverified"})
    assert await count(db, User) == 0


async def test_a_failed_code_exchange_is_reported(
    browser: httpx.AsyncClient, google: FakeGoogle
) -> None:
    google.token_status = 400
    response = await sign_in(browser, google)
    assert redirect_target(response) == ("/login", {"error": "google_failed"})
    assert "forge_session" not in browser.cookies


async def test_a_token_for_another_client_is_refused(
    browser: httpx.AsyncClient, google: FakeGoogle, db: AsyncSession
) -> None:
    google.overrides = {"aud": "other.apps.googleusercontent.com"}
    response = await sign_in(browser, google)
    assert redirect_target(response) == ("/login", {"error": "google_failed"})
    assert await count(db, User) == 0


async def test_an_existing_password_account_is_never_taken_over_by_email(
    app_with_google: FastAPI, browser: httpx.AsyncClient, google: FakeGoogle, db: AsyncSession
) -> None:
    """Someone registered grace@gmail.com with a password (FORGE does not verify emails).
    Signing in with that Google account must not land in, or merge with, their account."""
    owner = await register_actor(app_with_google, "Grace")
    google.email = owner.email

    response = await sign_in(browser, google)

    assert redirect_target(response) == ("/login", {"error": "google_account_exists"})
    assert "forge_session" not in browser.cookies
    assert await count(db, UserIdentity) == 0
    await owner.client.aclose()


async def test_a_deactivated_account_cannot_sign_in(
    browser: httpx.AsyncClient, google: FakeGoogle, app_with_google: FastAPI, db: AsyncSession
) -> None:
    async with make_client(app_with_google) as first:
        await sign_in(first, google)
    await db.execute(update(User).values(is_active=False))
    await db.commit()
    response = await sign_in(browser, google)
    assert redirect_target(response) == ("/login", {"error": "account_disabled"})


# ---------- connecting Google to an existing account ----------


async def test_a_signed_in_user_can_connect_google_and_then_use_it(
    app_with_google: FastAPI, google: FakeGoogle
) -> None:
    owner = await register_actor(app_with_google, "Grace")
    google.email = "someone.else@gmail.com"  # any Google account the owner chooses

    response = await sign_in(owner.client, google, intent="link")

    assert redirect_target(response) == ("/account", {"google": "linked"})
    me = (await owner.client.get("/api/v1/auth/me")).json()
    assert me["sign_in_methods"] == ["password", "google"]
    async with make_client(app_with_google) as other_browser:
        await sign_in(other_browser, google)
        assert (await other_browser.get("/api/v1/auth/me")).json()["id"] == owner.user_id
    await owner.client.aclose()


async def test_a_google_account_links_to_one_user_only(
    app_with_google: FastAPI, google: FakeGoogle
) -> None:
    grace = await register_actor(app_with_google, "Grace")
    alan = await register_actor(app_with_google, "Alan")
    await sign_in(grace.client, google, intent="link")

    response = await sign_in(alan.client, google, intent="link")
    assert redirect_target(response) == ("/account", {"error": "google_already_linked"})

    google.subject = "google-sub-2"
    response = await sign_in(grace.client, google, intent="link")
    assert redirect_target(response) == ("/account", {"error": "google_other_linked"})
    await grace.client.aclose()
    await alan.client.aclose()


async def test_connecting_needs_a_signed_in_user(
    browser: httpx.AsyncClient, db: AsyncSession
) -> None:
    response = await browser.get(START, params={"intent": "link"})
    assert redirect_target(response) == ("/login", {"error": "signed_out"})
    assert await db.scalar(select(func.count()).select_from(OAuthState)) == 0


# ---------- Google only (passwords off) ----------


async def test_password_sign_in_can_be_turned_off(app_with_google: FastAPI) -> None:
    app_with_google.state.settings = app_with_google.state.settings.model_copy(
        update={"password_auth_enabled": False}
    )
    async with make_client(app_with_google) as client:
        assert (await client.get("/api/v1/auth/methods")).json()["password"] is False
        login = await client.post(
            "/api/v1/auth/login", json={"email": "a@example.com", "password": PASSWORD}
        )
        register = await client.post(
            "/api/v1/auth/register",
            json={"email": "a@example.com", "password": PASSWORD, "display_name": "A"},
        )
    assert login.status_code == 403
    assert login.json()["error"]["code"] == "password_auth_disabled"
    assert register.status_code == 403


# ---------- local mode ----------


def local_client(
    app: FastAPI, *, host: str = "localhost", ip: str = "127.0.0.1"
) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, client=(ip, 50000)),
        base_url=f"http://{host}:8080",
        headers={CSRF_HEADER: "1"},
    )


def with_local_mode(app: FastAPI) -> FastAPI:
    app.state.settings = app.state.settings.model_copy(
        update={"local_mode": True, "local_owner_name": "Parth"}
    )
    return app


async def test_local_mode_is_off_by_default(app: FastAPI) -> None:
    async with local_client(app) as client:
        assert (await client.post("/api/v1/auth/local")).status_code == 404


async def test_local_mode_creates_the_owner_on_first_visit(app: FastAPI, db: AsyncSession) -> None:
    async with local_client(with_local_mode(app)) as client:
        assert (await client.get("/api/v1/auth/methods")).json()["local"] is True
        response = await client.post("/api/v1/auth/local")
        assert response.status_code == 200
        me = (await client.get("/api/v1/auth/me")).json()
    assert me["display_name"] == "Parth"
    assert me["sign_in_methods"] == []
    assert len(me["workspaces"]) == 1

    async with local_client(app, ip="172.18.0.1") as again:  # Docker's bridge address
        await again.post("/api/v1/auth/local")
        assert (await again.get("/api/v1/auth/me")).json()["id"] == me["id"]
    assert await count(db, User) == 1


async def test_local_mode_signs_in_the_existing_owner(app: FastAPI, db: AsyncSession) -> None:
    owner = await register_actor(app, "Parth")
    later = await register_actor(app, "Later")
    # One test transaction gives both rows the same now(); make the order explicit.
    await db.execute(
        update(User)
        .where(User.id == later.user_id)
        .values(created_at=datetime.now(UTC) + timedelta(minutes=1))
    )
    await db.commit()
    await later.client.aclose()
    async with local_client(with_local_mode(app)) as client:
        await client.post("/api/v1/auth/local")
        assert (await client.get("/api/v1/auth/me")).json()["id"] == owner.user_id
    await owner.client.aclose()


@pytest.mark.parametrize(
    ("host", "ip"),
    [
        ("localhost", "8.8.4.4"),
        ("forge.example.com", "127.0.0.1"),
        ("192.168.1.5", "192.168.1.9"),
    ],
    ids=["public-client", "public-host-name", "lan-address"],
)
async def test_local_mode_refuses_anything_but_localhost(
    app: FastAPI, db: AsyncSession, host: str, ip: str
) -> None:
    async with local_client(with_local_mode(app), host=host, ip=ip) as client:
        response = await client.post("/api/v1/auth/local")
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "local_mode_refused"
    assert await count(db, User) == 0


async def test_local_sign_in_needs_the_csrf_header(app: FastAPI) -> None:
    async with local_client(with_local_mode(app)) as client:
        del client.headers[CSRF_HEADER]
        response = await client.post("/api/v1/auth/local")
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "csrf_failed"
