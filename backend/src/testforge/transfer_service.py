"""Import and export use cases (database side). Parsing and file building live in
``testforge.transfer`` and are pure.

An import is all-or-nothing: if any row has a blocking problem nothing is saved, and on success
all cases, any new suites and the activity event commit together.
"""

import re
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from forge_core import activity
from forge_core.errors import InvalidError
from testforge.models import Suite, TestCase, TestCaseStatus
from testforge.progress import SUBJECT_PROJECT
from testforge.schemas import Step
from testforge.service import get_project
from testforge.transfer import (
    ExportCase,
    ImportResult,
    Table,
    build_cases,
    export_cases,
)

MAX_EXPORT = 5000


@dataclass(frozen=True)
class ImportPreview:
    result: ImportResult
    new_suites: list[str]
    existing_suites: list[str]


async def _suites_by_name(
    db: AsyncSession, workspace_id: uuid.UUID, project_id: uuid.UUID
) -> dict[str, Suite]:
    rows = await db.scalars(
        select(Suite).where(Suite.workspace_id == workspace_id, Suite.project_id == project_id)
    )
    return {s.name.strip().lower(): s for s in rows}


async def preview_import(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    project_id: uuid.UUID,
    table: Table,
    mapping: Mapping[str, int | None],
) -> ImportPreview:
    await get_project(db, workspace_id, project_id)
    result = build_cases(table, mapping)
    known = await _suites_by_name(db, workspace_id, project_id)
    new = [s for s in result.suites if s.lower() not in known]
    existing = [s for s in result.suites if s.lower() in known]
    return ImportPreview(result, new, existing)


@dataclass(frozen=True)
class ImportOutcome:
    created: int
    suites_created: int


async def commit_import(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    project_id: uuid.UUID,
    user_id: uuid.UUID,
    table: Table,
    mapping: Mapping[str, int | None],
    *,
    filename: str,
) -> ImportOutcome:
    preview = await preview_import(db, workspace_id, project_id, table, mapping)
    result = preview.result
    if result.blocking:
        first = result.blocking[0]
        raise InvalidError(f"Nothing was imported. Row {first.row}: {first.message}")
    suites = await _suites_by_name(db, workspace_id, project_id)
    for name in preview.new_suites:
        suite = Suite(workspace_id=workspace_id, project_id=project_id, name=name)
        db.add(suite)
        suites[name.lower()] = suite
    await db.flush()
    for item in result.cases:
        steps = [Step(action=s["action"], expected=s["expected"]) for s in item.steps]
        db.add(
            TestCase(
                workspace_id=workspace_id,
                project_id=project_id,
                created_by=user_id,
                title=item.title,
                preconditions=item.preconditions,
                steps=[s.model_dump(mode="json") for s in steps],
                priority=item.priority,
                status=item.status,
                suite_id=suites[item.suite.lower()].id if item.suite else None,
            )
        )
    # One timeline entry for the whole import, with no XP: bulk-loaded rows aren't QA work
    # done in FORGE, and per-row XP would make importing a spreadsheet a way to farm levels.
    await activity.record(
        db,
        workspace_id=workspace_id,
        user_id=user_id,
        kind="cases.imported",
        title=f"Imported {len(result.cases)} test case(s) from {filename[:120]}",
        subject_type=SUBJECT_PROJECT,
        subject_id=project_id,
        scope_id=project_id,
        details={"cases": len(result.cases), "suites_created": len(preview.new_suites)},
    )
    await db.commit()
    return ImportOutcome(len(result.cases), len(preview.new_suites))


def _slug(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "-", text).strip("-")[:60] or "project"


@dataclass(frozen=True)
class ExportFile:
    content: bytes
    filename: str


async def export_project(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    project_id: uuid.UUID,
    *,
    fmt: str,
    status: TestCaseStatus | None,
    tz: ZoneInfo,
) -> ExportFile:
    project = await get_project(db, workspace_id, project_id)
    suites = {s.id: s.name for s in (await _suites_by_name(db, workspace_id, project_id)).values()}
    query = select(TestCase).where(
        TestCase.workspace_id == workspace_id, TestCase.project_id == project_id
    )
    if status is not None:
        query = query.where(TestCase.status == status)
    rows = list(await db.scalars(query.order_by(TestCase.title, TestCase.id).limit(MAX_EXPORT + 1)))
    if len(rows) > MAX_EXPORT:
        raise InvalidError(f"Exports are limited to {MAX_EXPORT} test cases. Filter by status.")
    cases = [
        ExportCase(
            title=c.title,
            suite=suites.get(c.suite_id, "") if c.suite_id else "",
            priority=str(c.priority),
            status=str(c.status),
            preconditions=c.preconditions,
            steps=[
                {"action": str(s.get("action", "")), "expected": str(s.get("expected", ""))}
                for s in c.steps
            ],
        )
        for c in rows
    ]
    now = datetime.now(tz)
    title = f"{project.name}: test cases"
    content = export_cases(cases, fmt, title=title, generated=now)
    return ExportFile(content, f"{_slug(project.name)}-test-cases-{now:%Y%m%d}.{fmt}")
