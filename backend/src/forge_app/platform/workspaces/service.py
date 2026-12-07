"""Workspace use cases. Authorisation (member or owner) is checked by the caller's context."""

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from forge_app.platform.auth import repository as users
from forge_app.platform.auth.models import User
from forge_app.platform.errors import ConflictError, NotFoundError
from forge_app.platform.workspaces import repository
from forge_app.platform.workspaces.models import Membership, Role, Workspace
from forge_core.runtime import AUTONOMY_LEVELS, Autonomy


async def create_workspace(db: AsyncSession, *, owner: User, name: str) -> Workspace:
    """Create a workspace with ``owner`` as its first Owner. Does not commit."""
    workspace = Workspace(name=name, created_by=owner.id)
    db.add(workspace)
    await db.flush()
    db.add(Membership(workspace_id=workspace.id, user_id=owner.id, role=Role.OWNER))
    await db.flush()
    return workspace


def personal_workspace_name(display_name: str) -> str:
    return f"{display_name}'s workspace"[:100]


async def update(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    *,
    name: str | None = None,
    max_autonomy: str | None = None,
) -> Workspace:
    workspace = await db.get(Workspace, workspace_id)
    if workspace is None:
        raise NotFoundError("Workspace not found.")
    if name is not None:
        workspace.name = name
    if max_autonomy is not None:
        workspace.max_autonomy = max_autonomy
    await db.commit()
    return workspace


async def max_autonomy(db: AsyncSession, workspace_id: uuid.UUID) -> Autonomy:
    """The workspace's autonomy cap for new runs; the most careful level if unreadable."""
    value = await db.scalar(select(Workspace.max_autonomy).where(Workspace.id == workspace_id))
    for level in AUTONOMY_LEVELS:
        if level == value:
            return level
    return "assist"


async def add_member(
    db: AsyncSession, workspace_id: uuid.UUID, *, email: str, role: Role
) -> tuple[User, Role]:
    user = await users.get_user_by_email(db, email.strip().lower())
    if user is None or not user.is_active:
        raise NotFoundError("No active account uses that email. Ask them to register first.")
    if await repository.get_membership(db, workspace_id, user.id) is not None:
        raise ConflictError("That person is already a member.")
    db.add(Membership(workspace_id=workspace_id, user_id=user.id, role=role))
    await db.commit()
    return user, role


async def _membership_or_404(
    db: AsyncSession, workspace_id: uuid.UUID, user_id: uuid.UUID
) -> Membership:
    membership = await repository.get_membership(db, workspace_id, user_id)
    if membership is None:
        raise NotFoundError("Member not found.")
    return membership


async def _guard_last_owner(db: AsyncSession, membership: Membership) -> None:
    if (
        membership.role == Role.OWNER
        and await repository.count_owners(db, membership.workspace_id) <= 1
    ):
        raise ConflictError("A workspace needs at least one Owner.")


async def change_role(
    db: AsyncSession, workspace_id: uuid.UUID, user_id: uuid.UUID, role: Role
) -> Membership:
    membership = await _membership_or_404(db, workspace_id, user_id)
    if role != Role.OWNER:
        await _guard_last_owner(db, membership)
    membership.role = role
    await db.commit()
    return membership


async def remove_member(db: AsyncSession, workspace_id: uuid.UUID, user_id: uuid.UUID) -> None:
    membership = await _membership_or_404(db, workspace_id, user_id)
    await _guard_last_owner(db, membership)
    await db.delete(membership)
    await db.commit()
