import uuid

from fastapi import APIRouter, HTTPException, status

from forge_app.platform.auth.dependencies import CurrentUser, DbSession
from forge_app.platform.workspaces import repository, service
from forge_app.platform.workspaces.context import OwnerCtx, WorkspaceCtx
from forge_app.platform.workspaces.models import Role
from forge_app.platform.workspaces.schemas import (
    MemberAdd,
    MemberRead,
    MemberUpdate,
    WorkspaceCreate,
    WorkspaceRead,
    WorkspaceUpdate,
)

router = APIRouter(tags=["workspaces"])


@router.get("/workspaces", response_model=list[WorkspaceRead])
async def list_my_workspaces(user: CurrentUser, db: DbSession) -> list[WorkspaceRead]:
    rows = await repository.list_workspaces_for_user(db, user.id)
    return [WorkspaceRead.of(ws, role) for ws, role in rows]


@router.post("/workspaces", response_model=WorkspaceRead, status_code=status.HTTP_201_CREATED)
async def create_workspace(
    body: WorkspaceCreate, user: CurrentUser, db: DbSession
) -> WorkspaceRead:
    workspace = await service.create_workspace(db, owner=user, name=body.name)
    await db.commit()
    return WorkspaceRead.of(workspace, Role.OWNER)


@router.get("/w/{workspace_id}", response_model=WorkspaceRead)
async def get_workspace(ctx: WorkspaceCtx, db: DbSession) -> WorkspaceRead:
    for workspace, role in await repository.list_workspaces_for_user(db, ctx.user.id):
        if workspace.id == ctx.workspace_id:
            return WorkspaceRead.of(workspace, role)
    raise HTTPException(status.HTTP_404_NOT_FOUND, "Workspace not found.")  # pragma: no cover


@router.patch("/w/{workspace_id}", response_model=WorkspaceRead)
async def update_workspace(body: WorkspaceUpdate, ctx: OwnerCtx, db: DbSession) -> WorkspaceRead:
    """Rename the workspace or change how much its runs may do without asking."""
    workspace = await service.update(
        db, ctx.workspace_id, name=body.name, max_autonomy=body.max_autonomy
    )
    return WorkspaceRead.of(workspace, ctx.role)


@router.get("/w/{workspace_id}/members", response_model=list[MemberRead])
async def list_members(ctx: WorkspaceCtx, db: DbSession) -> list[MemberRead]:
    return [
        MemberRead(user_id=u.id, email=u.email, display_name=u.display_name, role=role)
        for u, role in await repository.list_members(db, ctx.workspace_id)
    ]


@router.post(
    "/w/{workspace_id}/members", response_model=MemberRead, status_code=status.HTTP_201_CREATED
)
async def add_member(body: MemberAdd, ctx: OwnerCtx, db: DbSession) -> MemberRead:
    user, role = await service.add_member(db, ctx.workspace_id, email=body.email, role=body.role)
    return MemberRead(user_id=user.id, email=user.email, display_name=user.display_name, role=role)


@router.patch("/w/{workspace_id}/members/{user_id}", response_model=MemberUpdate)
async def change_member_role(
    user_id: uuid.UUID, body: MemberUpdate, ctx: OwnerCtx, db: DbSession
) -> MemberUpdate:
    membership = await service.change_role(db, ctx.workspace_id, user_id, body.role)
    return MemberUpdate(role=membership.role)


@router.delete("/w/{workspace_id}/members/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_member(user_id: uuid.UUID, ctx: WorkspaceCtx, db: DbSession) -> None:
    # Owners may remove anyone; a Member may only remove themselves (leave).
    if not ctx.is_owner and user_id != ctx.user.id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only workspace Owners can do this.")
    await service.remove_member(db, ctx.workspace_id, user_id)
