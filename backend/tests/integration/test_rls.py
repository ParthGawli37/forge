"""Postgres row-level security, tested below the application: even a query with no workspace
filter cannot see or write another workspace's rows when the API's database role is used."""

import uuid

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from forge_app.platform.auth.models import User
from forge_app.platform.db import set_workspace
from forge_app.platform.workspaces.models import Workspace
from forge_app.settings import Settings
from testforge.models import Project

pytestmark = [pytest.mark.anyio, pytest.mark.integration]


@pytest.fixture(autouse=True)
def require_separate_runtime_role() -> None:
    if Settings().migration_database_url is None:  # type: ignore[call-arg]
        pytest.skip("RLS needs the API to run as a non-owner role")


async def _two_workspaces(db: AsyncSession) -> tuple[uuid.UUID, uuid.UUID]:
    user = User(email=f"{uuid.uuid4()}@example.com", password_hash="x", display_name="U")
    db.add(user)
    await db.flush()
    a, b = Workspace(name="A", created_by=user.id), Workspace(name="B", created_by=user.id)
    db.add_all([a, b])
    await db.flush()
    return a.id, b.id


async def test_unfiltered_query_sees_only_the_current_workspace(db: AsyncSession) -> None:
    ws_a, ws_b = await _two_workspaces(db)
    await set_workspace(db, str(ws_a))
    db.add(Project(workspace_id=ws_a, name="A's project"))
    await db.flush()
    await set_workspace(db, str(ws_b))
    db.add(Project(workspace_id=ws_b, name="B's project"))
    await db.flush()

    # Deliberately no WHERE clause: RLS alone must hide A's row.
    names = list(await db.scalars(select(Project.name)))

    assert names == ["B's project"]


async def test_without_a_workspace_setting_nothing_is_visible(db: AsyncSession) -> None:
    ws_a, _ = await _two_workspaces(db)
    await set_workspace(db, str(ws_a))
    db.add(Project(workspace_id=ws_a, name="Hidden"))
    await db.flush()
    db.info.pop("workspace_id")
    await db.execute(text("SELECT set_config('app.workspace_id', '', true)"))

    count = await db.scalar(select(func.count()).select_from(Project))

    assert count == 0


async def test_writing_a_row_into_another_workspace_is_refused(db: AsyncSession) -> None:
    ws_a, ws_b = await _two_workspaces(db)
    await set_workspace(db, str(ws_a))

    db.add(Project(workspace_id=ws_b, name="Smuggled"))
    with pytest.raises(DBAPIError, match="row-level security"):
        await db.flush()
