"""The workspace a request acts in. Every tenant route depends on ``WorkspaceCtx``."""

import uuid
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, HTTPException, status

from forge_app.platform.auth.dependencies import CurrentUser, DbSession
from forge_app.platform.auth.models import User
from forge_app.platform.db import set_workspace
from forge_app.platform.errors import NotFoundError
from forge_app.platform.workspaces import repository
from forge_app.platform.workspaces.models import Role


@dataclass(frozen=True)
class WorkspaceContext:
    workspace_id: uuid.UUID
    user: User
    role: Role

    @property
    def is_owner(self) -> bool:
        return self.role == Role.OWNER


async def workspace_context(
    workspace_id: uuid.UUID, user: CurrentUser, db: DbSession
) -> WorkspaceContext:
    membership = await repository.get_membership(db, workspace_id, user.id)
    if membership is None:
        # 404, not 403: a non-member must not learn that the workspace exists.
        raise NotFoundError("Workspace not found.")
    await set_workspace(db, str(workspace_id))
    return WorkspaceContext(workspace_id=workspace_id, user=user, role=membership.role)


WorkspaceCtx = Annotated[WorkspaceContext, Depends(workspace_context)]


async def owner_context(ctx: WorkspaceCtx) -> WorkspaceContext:
    if not ctx.is_owner:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only workspace Owners can do this.")
    return ctx


OwnerCtx = Annotated[WorkspaceContext, Depends(owner_context)]
