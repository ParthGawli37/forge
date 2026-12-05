"""Input and output shapes for TESTFORGE. Pydantic is a validation library, not a web framework."""

import uuid
from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from testforge.models import Priority, TestCaseStatus

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]
LongText = Annotated[str, Field(max_length=10_000)]


class _Read(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class ProjectCreate(BaseModel):
    name: Name
    description: LongText = ""


class ProjectUpdate(BaseModel):
    name: Name | None = None
    description: LongText | None = None


class ProjectRead(_Read):
    id: uuid.UUID
    name: str
    description: str
    created_at: datetime
    updated_at: datetime


class SuiteCreate(BaseModel):
    name: Name
    description: LongText = ""


class SuiteUpdate(BaseModel):
    name: Name | None = None
    description: LongText | None = None


class SuiteRead(_Read):
    id: uuid.UUID
    project_id: uuid.UUID
    name: str
    description: str


class Step(BaseModel):
    id: uuid.UUID = Field(default_factory=uuid.uuid4)
    action: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
    expected: Annotated[str, Field(max_length=2000)] = ""


Steps = Annotated[list[Step], Field(max_length=100)]


class TestCaseCreate(BaseModel):
    __test__ = False
    title: Title
    suite_id: uuid.UUID | None = None
    preconditions: LongText = ""
    steps: Steps = []
    priority: Priority = Priority.MEDIUM
    status: TestCaseStatus = TestCaseStatus.DRAFT


class TestCaseUpdate(BaseModel):
    __test__ = False
    title: Title | None = None
    suite_id: uuid.UUID | None = None
    preconditions: LongText | None = None
    steps: Steps | None = None
    priority: Priority | None = None
    status: TestCaseStatus | None = None


class TestCaseRead(_Read):
    __test__ = False
    id: uuid.UUID
    project_id: uuid.UUID
    suite_id: uuid.UUID | None
    title: str
    preconditions: str
    steps: list[Step]
    priority: Priority
    status: TestCaseStatus
    created_at: datetime
    updated_at: datetime


class Page[T](BaseModel):
    items: list[T]
    total: int
    limit: int
    offset: int
