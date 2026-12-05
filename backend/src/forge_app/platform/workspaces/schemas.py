import uuid
from typing import Annotated

from pydantic import BaseModel, EmailStr, StringConstraints

from forge_app.platform.workspaces.models import Role

WorkspaceName = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)
]


class WorkspaceCreate(BaseModel):
    name: WorkspaceName


class WorkspaceUpdate(BaseModel):
    name: WorkspaceName


class WorkspaceRead(BaseModel):
    id: uuid.UUID
    name: str
    role: Role  # the caller's role in this workspace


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
