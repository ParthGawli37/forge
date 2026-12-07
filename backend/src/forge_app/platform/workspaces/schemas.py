import uuid
from typing import Annotated, Literal

from pydantic import BaseModel, EmailStr, StringConstraints

from forge_app.platform.workspaces.models import Role, Workspace

WorkspaceName = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)
]


class WorkspaceCreate(BaseModel):
    name: WorkspaceName


AutonomyLevel = Literal["assist", "supervised", "autonomous"]


class WorkspaceUpdate(BaseModel):
    """Owner-only. Either field may be left out."""

    name: WorkspaceName | None = None
    max_autonomy: AutonomyLevel | None = None


class WorkspaceRead(BaseModel):
    id: uuid.UUID
    name: str
    role: Role  # the caller's role in this workspace
    # The most a run here may do without asking (ADR 0033).
    max_autonomy: str

    @classmethod
    def of(cls, workspace: Workspace, role: Role) -> "WorkspaceRead":
        return cls(
            id=workspace.id, name=workspace.name, role=role, max_autonomy=workspace.max_autonomy
        )


class MemberRead(BaseModel):
    user_id: uuid.UUID
    email: str
    display_name: str
    role: Role


class MemberAdd(BaseModel):
    email: EmailStr
    role: Role = Role.MEMBER


class MemberUpdate(BaseModel):
    role: Role
