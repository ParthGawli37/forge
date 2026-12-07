from collections.abc import AsyncIterator

import pytest
from fastapi import FastAPI
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from forge_app.platform.db import WORKSPACE_SETTING, set_workspace
from tests.integration.helpers import Actor, register_actor

pytestmark = [pytest.mark.anyio, pytest.mark.integration]


@pytest.fixture
async def alice(app: FastAPI) -> AsyncIterator[Actor]:
    actor = await register_actor(app, "Alice")
    yield actor
    await actor.client.aclose()


@pytest.fixture
async def bob(app: FastAPI) -> AsyncIterator[Actor]:
    actor = await register_actor(app, "Bob")
    yield actor
    await actor.client.aclose()


async def test_registration_creates_a_personal_workspace_owned_by_the_user(alice: Actor) -> None:
    me = (await alice.client.get("/api/v1/auth/me")).json()

    assert me["workspaces"] == [
        {
            "id": alice.workspace_id,
            "name": "Alice's workspace",
            "role": "owner",
            "max_autonomy": "supervised",
        }
    ]


async def test_create_and_list_workspaces(alice: Actor) -> None:
    created = await alice.client.post("/api/v1/workspaces", json={"name": "QA team"})

    assert created.status_code == 201
    assert created.json()["role"] == "owner"
    # Order is by creation time; inside one test transaction both rows share now(), so compare sets.
    names = {w["name"] for w in (await alice.client.get("/api/v1/workspaces")).json()}
    assert names == {"Alice's workspace", "QA team"}


async def test_owner_adds_a_member_who_then_sees_the_workspace(alice: Actor, bob: Actor) -> None:
    added = await alice.client.post(
        f"/api/v1/w/{alice.workspace_id}/members", json={"email": "BOB@example.com"}
    )

    assert added.status_code == 201
    assert added.json()["role"] == "member"
    seen = await bob.client.get(f"/api/v1/w/{alice.workspace_id}")
    assert seen.status_code == 200
    assert seen.json()["role"] == "member"


async def test_member_cannot_manage_the_workspace(alice: Actor, bob: Actor) -> None:
    await alice.client.post(f"/api/v1/w/{alice.workspace_id}/members", json={"email": bob.email})

    rename = await bob.client.patch(f"/api/v1/w/{alice.workspace_id}", json={"name": "Mine now"})
    invite = await bob.client.post(
        f"/api/v1/w/{alice.workspace_id}/members", json={"email": "carol@example.com"}
    )
    kick = await bob.client.delete(f"/api/v1/w/{alice.workspace_id}/members/{alice.user_id}")

    assert rename.status_code == invite.status_code == kick.status_code == 403


async def test_member_can_leave(alice: Actor, bob: Actor) -> None:
    await alice.client.post(f"/api/v1/w/{alice.workspace_id}/members", json={"email": bob.email})

    left = await bob.client.delete(f"/api/v1/w/{alice.workspace_id}/members/{bob.user_id}")

    assert left.status_code == 204
    assert (await bob.client.get(f"/api/v1/w/{alice.workspace_id}")).status_code == 404


async def test_the_last_owner_cannot_leave_or_be_demoted(alice: Actor) -> None:
    ws = alice.workspace_id
    leave = await alice.client.delete(f"/api/v1/w/{ws}/members/{alice.user_id}")
    demote = await alice.client.patch(
        f"/api/v1/w/{ws}/members/{alice.user_id}", json={"role": "member"}
    )

    assert leave.status_code == demote.status_code == 409


async def test_promoted_member_can_then_demote_the_original_owner(alice: Actor, bob: Actor) -> None:
    ws = alice.workspace_id
    await alice.client.post(f"/api/v1/w/{ws}/members", json={"email": bob.email, "role": "owner"})

    demote = await bob.client.patch(
        f"/api/v1/w/{ws}/members/{alice.user_id}", json={"role": "member"}
    )

    assert demote.status_code == 200


async def test_adding_an_unknown_or_existing_member_fails_clearly(alice: Actor, bob: Actor) -> None:
    ws = alice.workspace_id
    unknown = await alice.client.post(
        f"/api/v1/w/{ws}/members", json={"email": "nobody@example.com"}
    )
    await alice.client.post(f"/api/v1/w/{ws}/members", json={"email": bob.email})
    again = await alice.client.post(f"/api/v1/w/{ws}/members", json={"email": bob.email})

    assert unknown.status_code == 404
    assert again.status_code == 409


async def test_set_workspace_survives_a_commit(db: AsyncSession) -> None:
    """The RLS setting must still apply after a service commits mid-request."""
    await set_workspace(db, "11111111-1111-1111-1111-111111111111")
    await db.commit()

    value = await db.scalar(
        text("SELECT current_setting(:name, true)"), {"name": WORKSPACE_SETTING}
    )

    assert value == "11111111-1111-1111-1111-111111111111"


async def test_the_api_does_not_connect_as_a_table_owner(db: AsyncSession) -> None:
    """Table owners bypass RLS, so the runtime role must own nothing and not bypass RLS.

    Skipped only for single-role setups where no MIGRATION_DATABASE_URL is configured.
    """
    from forge_app.settings import Settings

    if Settings().migration_database_url is None:  # type: ignore[call-arg]
        pytest.skip("single-role database setup")
    role = await db.scalar(text("SELECT current_user"))
    owns = await db.scalar(
        text(
            "SELECT count(*) FROM pg_tables"
            " WHERE schemaname = 'public' AND tableowner = current_user"
        )
    )
    bypass = await db.scalar(
        text("SELECT rolbypassrls OR rolsuper FROM pg_roles WHERE rolname = current_user")
    )

    assert owns == 0, f"{role} owns tables"
    assert bypass is False
    can_move_schema = await db.scalar(
        text("SELECT has_table_privilege(current_user, 'alembic_version', 'UPDATE')")
    )
    assert can_move_schema is False, "only the migration role may change the schema version"
