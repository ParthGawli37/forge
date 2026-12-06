"""Flaky test detection over a project's stored runs (ADR 0029).

One query loads the passed and failed results of the project's most recent runs, narrow rows
only, and hands them to the pure detector in ``testforge.flakiness.detection``. Scoped by
workspace in the query, and by RLS.
"""

import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from testforge.flakiness.detection import Execution, FlakinessSummary, detect, error_excerpt
from testforge.models import ResultStatus, TestResult, TestRun
from testforge.service import get_project

RECENT_RUNS = 60  # runs per project considered; each test is then scored on its last 30


def identity(
    test_case_id: uuid.UUID | None, external_id: str | None, browser: str, title: str, loc: str
) -> tuple[str, str]:
    """(key, family). Manual results follow their test case; imported ones the tool's test id
    per browser project, so the same test in two browsers is two histories of one family."""
    if test_case_id is not None:
        return f"case:{test_case_id}", ""
    if external_id:
        return f"ext:{external_id}|{browser}", f"ext:{external_id}"
    return f"title:{title}|{loc}|{browser}", f"title:{title}|{loc}"


async def executions(db: AsyncSession, ws: uuid.UUID, project_id: uuid.UUID) -> list[Execution]:
    recent = (
        select(TestRun.id)
        .where(TestRun.workspace_id == ws, TestRun.project_id == project_id)
        .order_by(TestRun.created_at.desc(), TestRun.id)
        .limit(RECENT_RUNS)
        .scalar_subquery()
    )
    when = func.coalesce(TestResult.executed_at, TestRun.started_at, TestRun.created_at)
    rows = await db.execute(
        select(
            TestResult.test_case_id,
            TestResult.external_id,
            TestResult.browser,
            TestResult.title,
            TestResult.location,
            TestResult.status,
            TestResult.flaky,
            TestResult.signature,
            func.left(TestResult.note, 600),
            TestRun.id,
            TestRun.name,
            TestRun.build_label,
            when,
        )
        .join(TestRun, (TestRun.id == TestResult.run_id) & (TestRun.workspace_id == ws))
        .where(
            TestResult.workspace_id == ws,
            TestRun.project_id == project_id,
            TestResult.run_id.in_(recent),
            TestResult.status.in_([ResultStatus.PASSED, ResultStatus.FAILED]),
        )
    )
    out: list[Execution] = []
    for (
        case_id,
        ext,
        browser,
        title,
        loc,
        status,
        flaky,
        sig,
        note,
        run_id,
        name,
        build,
        at,
    ) in rows:
        key, family = identity(case_id, ext, browser, title, loc)
        passed = status == ResultStatus.PASSED
        out.append(
            Execution(
                key=key,
                title=title,
                browser=browser,
                location=loc,
                test_case_id=str(case_id) if case_id else None,
                passed=passed,
                retried_pass=bool(flaky) and passed,
                run_id=str(run_id),
                run_name=name,
                build=build,
                at=at,
                error="" if passed else error_excerpt(note or ""),
                signature=sig,
                family=family,
            )
        )
    return out


async def project_flakiness(
    db: AsyncSession, workspace_id: uuid.UUID, project_id: uuid.UUID
) -> FlakinessSummary:
    await get_project(db, workspace_id, project_id)  # 404 for another workspace's project
    return detect(await executions(db, workspace_id, project_id))
