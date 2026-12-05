"""Read-only access to TESTFORGE data for skills, scoped to one workspace.

Skills receive this through the turn's services; they never get a database session, so they
cannot write. Writes go through the runtime with approvals (M13).
"""

import uuid
from dataclasses import dataclass
from typing import Protocol, runtime_checkable

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from testforge.models import Project, TestCase, TestCaseStatus

SERVICE = "testforge"


@dataclass(frozen=True, slots=True)
class ProjectInfo:
    id: uuid.UUID
    name: str
    description: str


@dataclass(frozen=True, slots=True)
class CaseInfo:
    id: uuid.UUID
    title: str
    status: str
    priority: str


@runtime_checkable
class TestforgeReader(Protocol):
    async def projects(self) -> list[ProjectInfo]: ...
    async def find_project(self, name: str) -> ProjectInfo | None: ...
    async def case_counts(self, project_id: uuid.UUID) -> dict[str, int]: ...
    async def cases(
        self, project_id: uuid.UUID, status: str | None, limit: int = 10
    ) -> list[CaseInfo]: ...


class SqlTestforgeReader:
    def __init__(self, db: AsyncSession, workspace_id: uuid.UUID) -> None:
        self.db = db
        self.workspace_id = workspace_id

    async def projects(self) -> list[ProjectInfo]:
        rows = await self.db.scalars(
            select(Project).where(Project.workspace_id == self.workspace_id).order_by(Project.name)
        )
        return [ProjectInfo(p.id, p.name, p.description) for p in rows]

    async def find_project(self, name: str) -> ProjectInfo | None:
        project = await self.db.scalar(
            select(Project)
            .where(
                Project.workspace_id == self.workspace_id,
                func.lower(Project.name) == name.strip().lower(),
            )
            .limit(1)
        )
        return ProjectInfo(project.id, project.name, project.description) if project else None

    async def case_counts(self, project_id: uuid.UUID) -> dict[str, int]:
        rows = await self.db.execute(
            select(TestCase.status, func.count())
            .where(TestCase.workspace_id == self.workspace_id, TestCase.project_id == project_id)
            .group_by(TestCase.status)
        )
        counts = {s.value: 0 for s in TestCaseStatus}
        counts.update({str(status): int(n) for status, n in rows})
        return counts

    async def cases(
        self, project_id: uuid.UUID, status: str | None, limit: int = 10
    ) -> list[CaseInfo]:
        query = select(TestCase).where(
            TestCase.workspace_id == self.workspace_id, TestCase.project_id == project_id
        )
        if status:
            query = query.where(TestCase.status == TestCaseStatus(status))
        # Title breaks ties: rows created in one transaction share created_at.
        rows = await self.db.scalars(
            query.order_by(TestCase.created_at, TestCase.title, TestCase.id).limit(limit)
        )
        return [CaseInfo(c.id, c.title, c.status.value, c.priority.value) for c in rows]
