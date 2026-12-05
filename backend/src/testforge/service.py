"""TESTFORGE use cases for projects, suites and test cases.

Every function takes the workspace id explicitly and filters by it (the repository rule of
MVP ADR-003). Postgres RLS enforces the same rule again underneath.
"""

import uuid
from typing import Any

from sqlalchemy import Select, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from forge_core.errors import InvalidError, NotFoundError
from testforge import progress
from testforge.models import Project, Suite, TestCase, TestCaseStatus
from testforge.schemas import (
    ProjectCreate,
    ProjectUpdate,
    SuiteCreate,
    SuiteUpdate,
    TestCaseCreate,
    TestCaseUpdate,
)

MAX_PAGE = 200


async def _get[M: (Project, Suite, TestCase)](
    db: AsyncSession, model: type[M], workspace_id: uuid.UUID, obj_id: uuid.UUID
) -> M:
    obj = await db.scalar(
        select(model).where(model.workspace_id == workspace_id, model.id == obj_id)
    )
    if obj is None:
        raise NotFoundError(f"{model.__name__.replace('TestCase', 'Test case')} not found.")
    return obj


async def _page[M: (Project, Suite, TestCase)](
    db: AsyncSession, query: Select[M], limit: int, offset: int
) -> tuple[list[M], int]:
    total = await db.scalar(select(func.count()).select_from(query.order_by(None).subquery()))
    rows = await db.scalars(query.limit(min(limit, MAX_PAGE)).offset(offset))
    return list(rows), total or 0


def _apply(obj: object, changes: dict[str, Any]) -> None:
    for field, value in changes.items():
        setattr(obj, field, value)


# ---------- projects ----------


async def create_project(
    db: AsyncSession, workspace_id: uuid.UUID, user_id: uuid.UUID, data: ProjectCreate
) -> Project:
    project = Project(workspace_id=workspace_id, created_by=user_id, **data.model_dump())
    db.add(project)
    await db.flush()
    await progress.project_created(db, project, user_id)
    await db.commit()
    return project


async def list_projects(
    db: AsyncSession, workspace_id: uuid.UUID, *, limit: int, offset: int
) -> tuple[list[Project], int]:
    query = (
        select(Project)
        .where(Project.workspace_id == workspace_id)
        .order_by(Project.name, Project.id)
    )
    return await _page(db, query, limit, offset)


async def get_project(db: AsyncSession, workspace_id: uuid.UUID, project_id: uuid.UUID) -> Project:
    return await _get(db, Project, workspace_id, project_id)


async def update_project(
    db: AsyncSession, workspace_id: uuid.UUID, project_id: uuid.UUID, data: ProjectUpdate
) -> Project:
    project = await get_project(db, workspace_id, project_id)
    _apply(project, data.model_dump(exclude_unset=True, exclude_none=True))
    await db.commit()
    # updated_at is set by the database (onupdate=now()), so reload it instead of lazy-loading,
    # which async SQLAlchemy forbids.
    await db.refresh(project)
    return project


async def delete_project(db: AsyncSession, workspace_id: uuid.UUID, project_id: uuid.UUID) -> None:
    project = await get_project(db, workspace_id, project_id)
    await db.delete(project)  # suites and test cases go with it (ON DELETE CASCADE)
    await db.commit()


# ---------- suites ----------


async def create_suite(
    db: AsyncSession, workspace_id: uuid.UUID, project_id: uuid.UUID, data: SuiteCreate
) -> Suite:
    await get_project(db, workspace_id, project_id)
    suite = Suite(workspace_id=workspace_id, project_id=project_id, **data.model_dump())
    db.add(suite)
    await db.commit()
    return suite


async def list_suites(
    db: AsyncSession, workspace_id: uuid.UUID, project_id: uuid.UUID
) -> list[Suite]:
    await get_project(db, workspace_id, project_id)
    rows = await db.scalars(
        select(Suite)
        .where(Suite.workspace_id == workspace_id, Suite.project_id == project_id)
        .order_by(Suite.name, Suite.id)
    )
    return list(rows)


async def update_suite(
    db: AsyncSession, workspace_id: uuid.UUID, suite_id: uuid.UUID, data: SuiteUpdate
) -> Suite:
    suite = await _get(db, Suite, workspace_id, suite_id)
    _apply(suite, data.model_dump(exclude_unset=True, exclude_none=True))
    await db.commit()
    # updated_at is set by the database (onupdate=now()), so reload it instead of lazy-loading,
    # which async SQLAlchemy forbids.
    await db.refresh(suite)
    return suite


async def delete_suite(db: AsyncSession, workspace_id: uuid.UUID, suite_id: uuid.UUID) -> None:
    suite = await _get(db, Suite, workspace_id, suite_id)
    await db.delete(suite)
    await db.commit()


# ---------- test cases ----------


async def _check_suite(
    db: AsyncSession, workspace_id: uuid.UUID, project_id: uuid.UUID, suite_id: uuid.UUID | None
) -> None:
    if suite_id is None:
        return
    suite = await db.scalar(
        select(Suite).where(Suite.workspace_id == workspace_id, Suite.id == suite_id)
    )
    if suite is None or suite.project_id != project_id:
        raise InvalidError("The suite must belong to the same project.")


def _steps_json(steps: list[Any]) -> list[dict[str, Any]]:
    return [step.model_dump(mode="json") for step in steps]


async def create_test_case(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    project_id: uuid.UUID,
    user_id: uuid.UUID,
    data: TestCaseCreate,
) -> TestCase:
    await get_project(db, workspace_id, project_id)
    await _check_suite(db, workspace_id, project_id, data.suite_id)
    values = data.model_dump(exclude={"steps"})
    case = TestCase(
        workspace_id=workspace_id,
        project_id=project_id,
        created_by=user_id,
        steps=_steps_json(data.steps),
        **values,
    )
    db.add(case)
    await db.flush()
    await progress.case_created(db, case, user_id)
    await db.commit()
    return case


async def list_test_cases(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    project_id: uuid.UUID,
    *,
    status: TestCaseStatus | None,
    suite_id: uuid.UUID | None,
    limit: int,
    offset: int,
) -> tuple[list[TestCase], int]:
    await get_project(db, workspace_id, project_id)
    query = select(TestCase).where(
        TestCase.workspace_id == workspace_id, TestCase.project_id == project_id
    )
    if status is not None:
        query = query.where(TestCase.status == status)
    if suite_id is not None:
        query = query.where(TestCase.suite_id == suite_id)
    return await _page(db, query.order_by(TestCase.title, TestCase.id), limit, offset)


async def get_test_case(
    db: AsyncSession, workspace_id: uuid.UUID, test_case_id: uuid.UUID
) -> TestCase:
    return await _get(db, TestCase, workspace_id, test_case_id)


async def update_test_case(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    test_case_id: uuid.UUID,
    user_id: uuid.UUID,
    data: TestCaseUpdate,
) -> TestCase:
    case = await get_test_case(db, workspace_id, test_case_id)
    changes = data.model_dump(exclude_unset=True, exclude={"steps"})
    if "suite_id" in changes:
        await _check_suite(db, workspace_id, case.project_id, changes["suite_id"])
    changes = {k: v for k, v in changes.items() if v is not None or k == "suite_id"}
    if data.steps is not None:
        changes["steps"] = _steps_json(data.steps)
    _apply(case, changes)
    await progress.case_changed(db, case, user_id, edited=bool(changes))
    await db.commit()
    # updated_at is set by the database (onupdate=now()), so reload it instead of lazy-loading,
    # which async SQLAlchemy forbids.
    await db.refresh(case)
    return case


async def delete_test_case(
    db: AsyncSession, workspace_id: uuid.UUID, test_case_id: uuid.UUID
) -> None:
    case = await get_test_case(db, workspace_id, test_case_id)
    await db.delete(case)
    await db.commit()
