from datetime import UTC, datetime, timedelta

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from forge_app.platform.auth.models import Session, User
from tests.integration.conftest import make_client

pytestmark = [pytest.mark.anyio, pytest.mark.integration]

PASSWORD = "correct horse battery"


async def register(
    client: httpx.AsyncClient, email: str = "alice@example.com", password: str = PASSWORD
) -> httpx.Response:
    return await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": password, "display_name": "Alice"},
    )


async def test_register_creates_a_user_and_logs_them_in(client: httpx.AsyncClient) -> None:
    response = await register(client)

    assert response.status_code == 201
    assert response.json()["email"] == "alice@example.com"
    cookie = response.headers["set-cookie"]
    assert "forge_session=" in cookie
    assert "HttpOnly" in cookie
    assert "samesite=lax" in cookie.lower()
    me = await client.get("/api/v1/auth/me")
    assert me.status_code == 200
    assert me.json()["display_name"] == "Alice"


async def test_register_stores_only_hashes(client: httpx.AsyncClient, db: AsyncSession) -> None:
    response = await register(client)
    token = client.cookies["forge_session"]

    user = await db.scalar(select(User).where(User.id == response.json()["id"]))
    assert user is not None
    assert user.password_hash.startswith("$argon2id$")
    assert PASSWORD not in user.password_hash
    session = await db.scalar(select(Session).where(Session.user_id == user.id))
    assert session is not None
    assert token.encode() not in session.token_hash


async def test_email_is_unique_regardless_of_case(client: httpx.AsyncClient) -> None:
    await register(client, "alice@example.com")

    response = await register(client, "  ALICE@Example.com ")

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "conflict"


@pytest.mark.parametrize(
    ("email", "password"),
    [("not-an-email", PASSWORD), ("bob@example.com", "short"), ("bob@example.com", "x" * 129)],
)
async def test_register_validates_input(
    client: httpx.AsyncClient, email: str, password: str
) -> None:
    response = await register(client, email, password)

    assert response.status_code == 422


async def test_login_with_correct_password(app: FastAPI, client: httpx.AsyncClient) -> None:
    await register(client)
    async with make_client(app) as fresh:
        response = await fresh.post(
            "/api/v1/auth/login", json={"email": "Alice@example.com", "password": PASSWORD}
        )
        assert response.status_code == 200
        assert (await fresh.get("/api/v1/auth/me")).status_code == 200


async def test_wrong_password_and_unknown_email_look_the_same(client: httpx.AsyncClient) -> None:
    await register(client)

    wrong = await client.post(
        "/api/v1/auth/login", json={"email": "alice@example.com", "password": "wrong password!"}
    )
    unknown = await client.post(
        "/api/v1/auth/login", json={"email": "nobody@example.com", "password": PASSWORD}
    )

    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()
    assert wrong.json()["error"]["code"] == "invalid_credentials"


async def test_logout_ends_the_session_for_good(app: FastAPI, client: httpx.AsyncClient) -> None:
    await register(client)
    stolen_token = client.cookies["forge_session"]

    response = await client.post("/api/v1/auth/logout")

    assert response.status_code == 204
    assert (await client.get("/api/v1/auth/me")).status_code == 401
    # Replaying the old cookie must not work either: the session row is gone.
    async with make_client(app) as attacker:
        attacker.cookies.set("forge_session", stolen_token)
        assert (await attacker.get("/api/v1/auth/me")).status_code == 401


async def test_expired_session_is_rejected(client: httpx.AsyncClient, db: AsyncSession) -> None:
    await register(client)
    await db.execute(update(Session).values(expires_at=datetime.now(UTC) - timedelta(seconds=1)))
    await db.commit()

    assert (await client.get("/api/v1/auth/me")).status_code == 401


async def test_deactivated_user_loses_access(client: httpx.AsyncClient, db: AsyncSession) -> None:
    await register(client)
    await db.execute(update(User).values(is_active=False))
    await db.commit()

    assert (await client.get("/api/v1/auth/me")).status_code == 401
    login = await client.post(
        "/api/v1/auth/login", json={"email": "alice@example.com", "password": PASSWORD}
    )
    assert login.status_code == 401


async def test_me_without_a_cookie_is_401(client: httpx.AsyncClient) -> None:
    response = await client.get("/api/v1/auth/me")

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "unauthorized"


async def test_state_changing_request_without_csrf_header_is_refused(app: FastAPI) -> None:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as no_header:
        response = await no_header.post(
            "/api/v1/auth/login", json={"email": "a@example.com", "password": PASSWORD}
        )

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "csrf_failed"


async def test_repeated_failed_logins_are_rate_limited(client: httpx.AsyncClient) -> None:
    body = {"email": "victim@example.com", "password": "guess guess guess"}
    statuses = [(await client.post("/api/v1/auth/login", json=body)).status_code for _ in range(11)]

    assert statuses[:10] == [401] * 10
    assert statuses[10] == 429
    last = await client.post("/api/v1/auth/login", json=body)
    assert int(last.headers["retry-after"]) > 0
