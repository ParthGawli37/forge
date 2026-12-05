import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from forge_app.platform.auth.models import User
from forge_app.platform.workspaces.models import Membership, Role, Workspace


async def get_membership(
    db: AsyncSession, workspace_id: uuid.UUID, user_id: uuid.UUID
) -> Membership | None:
    return await db.get(Membership, (workspace_id, user_id))


async def list_workspaces_for_user(
    db: AsyncSession, user_id: uuid.UUID
) -> list[tuple[Workspace, Role]]:
    rows = await db.execute(
        select(Workspace, Membership.role)
        .join(Membership, Membership.workspace_id == Workspace.id)
        .where(Membership.user_id == user_id)
        .order_by(Workspace.created_at, Workspace.id)
    )
    return [(ws, role) for ws, role in rows]


async def list_members(db: AsyncSession, workspace_id: uuid.UUID) -> list[tuple[User, Role]]:
    rows = await db.execute(
        select(User, Membership.role)
        .join(Membership, Membership.user_id == User.id)
        .where(Membership.workspace_id == workspace_id)
        .order_by(User.display_name, User.id)
    )
    return [(user, role) for user, role in rows]


async def count_owners(db: AsyncSession, workspace_id: uuid.UUID) -> int:
    count = await db.scalar(
        select(func.count())
        .select_from(Membership)
        .where(Membership.workspace_id == workspace_id, Membership.role == Role.OWNER)
    )
    return count or 0
