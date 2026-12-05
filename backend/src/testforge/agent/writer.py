"""Workspace-scoped writes for runtime tools. Flushes only: the runtime commits the tool's
writes together with the step's status and audit event, so a run never half-records a step."""

import uuid
from collections.abc import Mapping, Sequence
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from forge_core.errors import NotFoundError
from testforge.models import Priority, Project, TestCase, TestCaseStatus
from testforge.schemas import Step

SERVICE = "testforge.writer"
MAX_CASES = 200


class SqlTestforgeWriter:
    def __init__(self, db: AsyncSession, workspace_id: uuid.UUID, user_id: uuid.UUID) -> None:
        self.db, self.workspace_id, self.user_id = db, workspace_id, user_id

    async def create_draft_cases(
        self, project_id: uuid.UUID, cases: Sequence[Mapping[str, Any]]
    ) -> list[uuid.UUID]:
        project = await self.db.scalar(
            select(Project.id).where(
                Project.workspace_id == self.workspace_id, Project.id == project_id
            )
        )
        if project is None:
            raise NotFoundError("Project not found.")
        rows = [
            TestCase(
                workspace_id=self.workspace_id,
                project_id=project_id,
                created_by=self.user_id,
                title=str(c["title"])[:300],
                preconditions=str(c.get("preconditions", ""))[:5000],
                steps=[Step.model_validate(s).model_dump(mode="json") for s in c.get("steps", [])],
                priority=Priority(c.get("priority", Priority.MEDIUM.value)),
                status=TestCaseStatus.DRAFT,
            )
            for c in cases[:MAX_CASES]
        ]
        self.db.add_all(rows)
        await self.db.flush()
        return [r.id for r in rows]
