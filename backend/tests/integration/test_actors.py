"""AI actors, their tokens and the bearer-token external API (ADR 0040)."""

import uuid
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from forge_app.platform.actors.models import ActorToken
from forge_app.platform.db import set_workspace
from forge_core.runtime.models import AuditEvent
from forge_core.runtime.service import audit
from tests.integration.helpers import Actor, register_actor

pytestmark = [pytest.mark.anyio, pytest.mark.integration]

ME = "/api/ext/v1/me"


def _bearer(app: FastAPI, token: str) -> httpx.AsyncClient:
    """A client like an MCP server or agent would be: no cookies, no CSRF header."""
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://test",
        headers={"Authorization": f"Bearer {token}"},
    )


async def _actor_with_token(
    owner: Actor, name: str = "Claude", workspace_id: str | None = None
) -> tuple[str, str, str]:
    ws = f"/api/v1/w/{workspace_id or owner.workspace_id}"
    actor = await owner.client.post(
        f"{ws}/actors",
        json={"kind": "llm_client", "name": name, "provider": "anthropic"},
    )
    assert actor.status_code == 201, actor.text
    issued = await owner.client.post(
        f"{ws}/actors/{actor.json()['id']}/tokens", json={"name": "desktop"}
    )
    assert issued.status_code == 201, issued.text
    assert issued.headers["cache-control"] == "no-store"
    return actor.json()["id"], issued.json()["id"], issued.json()["token"]


async def test_token_speaks_for_its_actor_as_a_member_on_behalf_of_the_owner(
    app: FastAPI,
) -> None:
    alice = await register_actor(app, "Alice")
    actor_id, _, token = await _actor_with_token(alice)

    async with _bearer(app, token) as agent:
        me = await agent.get(ME)

    assert me.status_code == 200, me.text
    body = me.json()
    assert body["actor"] == {
        "id": actor_id,
        "kind": "llm_client",
        "name": "Claude",
        "provider": "anthropic",
    }
    assert body["workspace"]["id"] == alice.workspace_id
    assert body["on_behalf_of"]["user_id"] == alice.user_id
    # Alice is the Owner, but an actor never gets more than a Member's rights.
    assert body["role"] == "member"


async def test_secret_is_shown_once_and_only_its_hash_is_stored(
    app: FastAPI, db: AsyncSession
) -> None:
    alice = await register_actor(app, "Alice")
    actor_id, token_id, token = await _actor_with_token(alice)
    ws = f"/api/v1/w/{alice.workspace_id}"

    listed = await alice.client.get(f"{ws}/actors/{actor_id}/tokens")

    assert token.startswith("fgt_") and len(token) > 40
    assert listed.json()[0]["id"] == token_id
    assert listed.json()[0]["prefix"] == token[:12]
    assert token not in listed.text
    stored = await db.scalar(select(ActorToken).where(ActorToken.prefix == token[:12]))
    assert stored is not None and token.encode() != stored.token_hash
    assert len(stored.token_hash) == 32
    assert stored.expires_at is not None  # 90 days unless asked otherwise


@pytest.mark.parametrize(
    "header",
    [None, "Bearer", "Bearer fgt_unknown", "Basic abc", "Bearer not-a-forge-token"],
)
async def test_missing_or_unknown_token_is_401(app: FastAPI, header: str | None) -> None:
    headers = {"Authorization": header} if header else {}
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test", headers=headers
    ) as client:
        response = await client.get(ME)

    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


async def test_a_session_cookie_does_not_open_the_external_api(app: FastAPI) -> None:
    alice = await register_actor(app, "Alice")

    assert (await alice.client.get(ME)).status_code == 401


async def test_a_token_does_not_open_the_session_api(app: FastAPI) -> None:
    alice = await register_actor(app, "Alice")
    _, _, token = await _actor_with_token(alice)

    async with _bearer(app, token) as agent:
        response = await agent.get(f"/api/v1/w/{alice.workspace_id}/projects")

    assert response.status_code == 401


async def test_revoked_token_stops_working(app: FastAPI) -> None:
    alice = await register_actor(app, "Alice")
    actor_id, token_id, token = await _actor_with_token(alice)
    ws = f"/api/v1/w/{alice.workspace_id}"

    revoked = await alice.client.delete(f"{ws}/actors/{actor_id}/tokens/{token_id}")

    assert revoked.status_code == 204
    async with _bearer(app, token) as agent:
        assert (await agent.get(ME)).status_code == 401
    actors = (await alice.client.get(f"{ws}/actors")).json()
    assert actors[0]["active_tokens"] == 0


async def test_expired_token_stops_working(app: FastAPI, db: AsyncSession) -> None:
    alice = await register_actor(app, "Alice")
    _, token_id, token = await _actor_with_token(alice)
    await db.execute(
        update(ActorToken)
        .where(ActorToken.id == token_id)
        .values(expires_at=datetime.now(UTC) - timedelta(seconds=1))
    )
    await db.commit()

    async with _bearer(app, token) as agent:
        assert (await agent.get(ME)).status_code == 401


async def test_disabling_the_actor_stops_its_tokens_and_enabling_restores_them(
    app: FastAPI,
) -> None:
    alice = await register_actor(app, "Alice")
    actor_id, _, token = await _actor_with_token(alice)
    ws = f"/api/v1/w/{alice.workspace_id}"

    disabled = await alice.client.patch(f"{ws}/actors/{actor_id}", json={"disabled": True})
    async with _bearer(app, token) as agent:
        while_disabled = (await agent.get(ME)).status_code
        await alice.client.patch(f"{ws}/actors/{actor_id}", json={"disabled": False})
        after_enabling = (await agent.get(ME)).status_code

    assert disabled.json()["disabled"] is True
    assert (while_disabled, after_enabling) == (401, 200)


async def test_token_stops_when_its_responsible_person_leaves_the_workspace(
    app: FastAPI,
) -> None:
    alice = await register_actor(app, "Alice")
    bob = await register_actor(app, "Bob")
    ws = f"/api/v1/w/{alice.workspace_id}"
    await alice.client.post(f"{ws}/members", json={"email": bob.email})
    await alice.client.patch(f"{ws}/members/{bob.user_id}", json={"role": "owner"})
    _, _, token = await _actor_with_token(bob, "Bob's agent", alice.workspace_id)
    async with _bearer(app, token) as agent:
        assert (await agent.get(ME)).status_code == 200

        left = await bob.client.delete(f"{ws}/members/{bob.user_id}")

        assert left.status_code == 204, left.text
        assert (await agent.get(ME)).status_code == 401


async def test_deleting_the_actor_deletes_its_tokens(app: FastAPI) -> None:
    alice = await register_actor(app, "Alice")
    actor_id, _, token = await _actor_with_token(alice)

    deleted = await alice.client.delete(f"/api/v1/w/{alice.workspace_id}/actors/{actor_id}")

    assert deleted.status_code == 204
    async with _bearer(app, token) as agent:
        assert (await agent.get(ME)).status_code == 401


async def test_names_are_unique_per_workspace(app: FastAPI) -> None:
    alice = await register_actor(app, "Alice")
    bob = await register_actor(app, "Bob")
    await _actor_with_token(alice, "Sentinel")

    again = await alice.client.post(
        f"/api/v1/w/{alice.workspace_id}/actors", json={"kind": "agent", "name": "Sentinel"}
    )
    elsewhere = await bob.client.post(
        f"/api/v1/w/{bob.workspace_id}/actors", json={"kind": "agent", "name": "Sentinel"}
    )

    assert again.status_code == 409
    assert elsewhere.status_code == 201


async def test_bad_kind_and_expiry_are_rejected(app: FastAPI) -> None:
    alice = await register_actor(app, "Alice")
    ws = f"/api/v1/w/{alice.workspace_id}"
    actor_id, _, _ = await _actor_with_token(alice)

    bad_kind = await alice.client.post(f"{ws}/actors", json={"kind": "human", "name": "X"})
    odd_expiries = [
        await alice.client.post(
            f"{ws}/actors/{actor_id}/tokens", json={"name": "t", "expires_in_days": days}
        )
        for days in (1, 31, 400)
    ]
    never = await alice.client.post(
        f"{ws}/actors/{actor_id}/tokens", json={"name": "t", "expires_in_days": None}
    )

    assert bad_kind.status_code == 422
    assert [r.status_code for r in odd_expiries] == [422, 422, 422]
    assert never.status_code == 201 and never.json()["expires_at"] is None


async def test_token_limit_per_actor(app: FastAPI) -> None:
    alice = await register_actor(app, "Alice")
    actor_id, _, _ = await _actor_with_token(alice)
    path = f"/api/v1/w/{alice.workspace_id}/actors/{actor_id}/tokens"
    for n in range(9):
        assert (await alice.client.post(path, json={"name": f"t{n}"})).status_code == 201

    eleventh = await alice.client.post(path, json={"name": "one too many"})

    assert eleventh.status_code == 409


async def test_actor_changes_are_audited_without_secrets(app: FastAPI, db: AsyncSession) -> None:
    alice = await register_actor(app, "Alice")
    actor_id, token_id, token = await _actor_with_token(alice)
    ws = f"/api/v1/w/{alice.workspace_id}"
    await alice.client.patch(f"{ws}/actors/{actor_id}", json={"description": "Desktop app"})
    await alice.client.delete(f"{ws}/actors/{actor_id}/tokens/{token_id}")

    events = list(
        await db.scalars(
            select(AuditEvent).where(AuditEvent.subject_type == "actor").order_by(AuditEvent.seq)
        )
    )

    assert [e.action for e in events] == [
        "actor.created",
        "actor.token_created",
        "actor.updated",
        "actor.token_revoked",
    ]
    assert {str(e.actor_id) for e in events} == {alice.user_id}
    assert all(token not in str(e.details) for e in events)


async def test_last_use_is_recorded(app: FastAPI) -> None:
    alice = await register_actor(app, "Alice")
    actor_id, _, token = await _actor_with_token(alice)
    ws = f"/api/v1/w/{alice.workspace_id}"

    async with _bearer(app, token) as agent:
        await agent.get(ME)

    tokens = (await alice.client.get(f"{ws}/actors/{actor_id}/tokens")).json()
    actors = (await alice.client.get(f"{ws}/actors")).json()
    assert tokens[0]["last_used_at"] is not None
    assert actors[0]["last_used_at"] == tokens[0]["last_used_at"]

    # Revoking the only used token keeps the actor's last use.
    await alice.client.delete(f"{ws}/actors/{actor_id}/tokens/{tokens[0]['id']}")
    after = (await alice.client.get(f"{ws}/actors")).json()[0]
    assert (after["active_tokens"], after["last_used_at"]) == (0, tokens[0]["last_used_at"])


async def test_audit_keeps_the_agent_after_the_actor_is_deleted(
    app: FastAPI, db: AsyncSession
) -> None:
    alice = await register_actor(app, "Alice")
    actor_id, _, _ = await _actor_with_token(alice)
    ws_id = uuid.UUID(alice.workspace_id)
    await set_workspace(db, alice.workspace_id)
    audit(
        db,
        ws_id,
        uuid.UUID(alice.user_id),
        "probe",
        "probe",
        ws_id,
        agent_actor_id=uuid.UUID(actor_id),
        via="api",
    )
    await db.commit()

    await alice.client.delete(f"/api/v1/w/{alice.workspace_id}/actors/{actor_id}")

    await set_workspace(db, alice.workspace_id)
    probe = await db.scalar(select(AuditEvent).where(AuditEvent.action == "probe"))
    deleted = await db.scalar(select(AuditEvent).where(AuditEvent.action == "actor.deleted"))
    assert probe is not None and str(probe.agent_actor_id) == actor_id and probe.via == "api"
    assert deleted is not None and str(deleted.subject_id) == actor_id
    assert deleted.details == {"name": "Claude"}
