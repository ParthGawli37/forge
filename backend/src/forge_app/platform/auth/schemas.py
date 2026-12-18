import uuid
from typing import Annotated

from pydantic import BaseModel, ConfigDict, EmailStr, Field, StringConstraints

from forge_app.platform.auth.security import PASSWORD_MAX_LENGTH, PASSWORD_MIN_LENGTH
from forge_app.platform.workspaces.schemas import WorkspaceRead

Password = Annotated[str, Field(min_length=PASSWORD_MIN_LENGTH, max_length=PASSWORD_MAX_LENGTH)]
DisplayName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]


class RegisterRequest(BaseModel):
    email: EmailStr
    password: Password
    display_name: DisplayName


class LoginRequest(BaseModel):
    email: EmailStr
    # No length rule on login: rejecting by length would reveal the policy for old accounts.
    password: Annotated[str, Field(max_length=PASSWORD_MAX_LENGTH)]


class UserRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: str
    display_name: str


class MeRead(UserRead):
    # "password" and/or linked identity providers such as "google".
    sign_in_methods: list[str]
    workspaces: list[WorkspaceRead]


class MethodsRead(BaseModel):
    password: bool
    google: bool
    local: bool
    # Whether model connections (the Models page) are switched on for this install.
    models: bool
