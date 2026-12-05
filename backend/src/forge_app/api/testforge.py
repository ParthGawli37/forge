"""TESTFORGE over HTTP. Routers only translate HTTP to service calls; no queries here."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Query, status

from forge_app.platform.auth.dependencies import DbSession
from forge_app.platform.workspaces.context import WorkspaceCtx
from testforge import service
from testforge.models import TestCaseStatus
from testforge.schemas import (
    Page,
    ProjectCreate,
    ProjectRead,
    ProjectUpdate,
    SuiteCreate,
    SuiteRead,
    SuiteUpdate,
    TestCaseCreate,
    TestCaseRead,
    TestCaseUpdate,
)

router = APIRouter(prefix="/w/{workspace_id}", tags=["testforge"])

Limit = Annotated[int, Query(ge=1, le=service.MAX_PAGE)]
Offset = Annotated[int, Query(ge=0)]


# ---------- projects ----------


@router.get("/projects", response_model=Page[ProjectRead])
async def list_projects(
    ctx: WorkspaceCtx, db: DbSession, limit: Limit = 50, offset: Offset = 0
) -> Page[ProjectRead]:
    items, total = await service.list_projects(db, ctx.workspace_id, limit=limit, offset=offset)
    return Page(
        items=[ProjectRead.model_validate(p) for p in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.post("/projects", response_model=ProjectRead, status_code=status.HTTP_201_CREATED)
async def create_project(body: ProjectCreate, ctx: WorkspaceCtx, db: DbSession) -> ProjectRead:
    project = await service.create_project(db, ctx.workspace_id, ctx.user.id, body)
    return ProjectRead.model_validate(project)


@router.get("/projects/{project_id}", response_model=ProjectRead)
async def get_project(project_id: uuid.UUID, ctx: WorkspaceCtx, db: DbSession) -> ProjectRead:
    return ProjectRead.model_validate(await service.get_project(db, ctx.workspace_id, project_id))


@router.patch("/projects/{project_id}", response_model=ProjectRead)
async def update_project(
    project_id: uuid.UUID, body: ProjectUpdate, ctx: WorkspaceCtx, db: DbSession
) -> ProjectRead:
    project = await service.update_project(db, ctx.workspace_id, project_id, body)
    return ProjectRead.model_validate(project)


@router.delete("/projects/{project_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_project(project_id: uuid.UUID, ctx: WorkspaceCtx, db: DbSession) -> None:
    await service.delete_project(db, ctx.workspace_id, project_id)


# ---------- suites ----------


@router.get("/projects/{project_id}/suites", response_model=list[SuiteRead])
async def list_suites(project_id: uuid.UUID, ctx: WorkspaceCtx, db: DbSession) -> list[SuiteRead]:
    suites = await service.list_suites(db, ctx.workspace_id, project_id)
    return [SuiteRead.model_validate(s) for s in suites]


@router.post(
    "/projects/{project_id}/suites", response_model=SuiteRead, status_code=status.HTTP_201_CREATED
)
async def create_suite(
    project_id: uuid.UUID, body: SuiteCreate, ctx: WorkspaceCtx, db: DbSession
) -> SuiteRead:
    return SuiteRead.model_validate(
        await service.create_suite(db, ctx.workspace_id, project_id, body)
    )


@router.patch("/suites/{suite_id}", response_model=SuiteRead)
async def update_suite(
    suite_id: uuid.UUID, body: SuiteUpdate, ctx: WorkspaceCtx, db: DbSession
) -> SuiteRead:
    return SuiteRead.model_validate(
        await service.update_suite(db, ctx.workspace_id, suite_id, body)
    )


@router.delete("/suites/{suite_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_suite(suite_id: uuid.UUID, ctx: WorkspaceCtx, db: DbSession) -> None:
    await service.delete_suite(db, ctx.workspace_id, suite_id)


# ---------- test cases ----------


@router.get("/projects/{project_id}/test-cases", response_model=Page[TestCaseRead])
async def list_test_cases(
    project_id: uuid.UUID,
    ctx: WorkspaceCtx,
    db: DbSession,
    status_filter: Annotated[TestCaseStatus | None, Query(alias="status")] = None,
    suite_id: uuid.UUID | None = None,
    limit: Limit = 50,
    offset: Offset = 0,
) -> Page[TestCaseRead]:
    items, total = await service.list_test_cases(
        db,
        ctx.workspace_id,
        project_id,
        status=status_filter,
        suite_id=suite_id,
        limit=limit,
        offset=offset,
    )
    return Page(
        items=[TestCaseRead.model_validate(c) for c in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.post(
    "/projects/{project_id}/test-cases",
    response_model=TestCaseRead,
    status_code=status.HTTP_201_CREATED,
)
async def create_test_case(
    project_id: uuid.UUID, body: TestCaseCreate, ctx: WorkspaceCtx, db: DbSession
) -> TestCaseRead:
    case = await service.create_test_case(db, ctx.workspace_id, project_id, ctx.user.id, body)
    return TestCaseRead.model_validate(case)


@router.get("/test-cases/{test_case_id}", response_model=TestCaseRead)
async def get_test_case(test_case_id: uuid.UUID, ctx: WorkspaceCtx, db: DbSession) -> TestCaseRead:
    return TestCaseRead.model_validate(
        await service.get_test_case(db, ctx.workspace_id, test_case_id)
    )


@router.patch("/test-cases/{test_case_id}", response_model=TestCaseRead)
async def update_test_case(
    test_case_id: uuid.UUID, body: TestCaseUpdate, ctx: WorkspaceCtx, db: DbSession
) -> TestCaseRead:
    case = await service.update_test_case(db, ctx.workspace_id, test_case_id, ctx.user.id, body)
    return TestCaseRead.model_validate(case)


@router.delete("/test-cases/{test_case_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_test_case(test_case_id: uuid.UUID, ctx: WorkspaceCtx, db: DbSession) -> None:
    await service.delete_test_case(db, ctx.workspace_id, test_case_id)
