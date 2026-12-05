"""Test execution use cases: start a run from a project's cases, record results, complete it.

A run copies each case (title, preconditions, steps, priority, suite name) when it starts, so
the record of what was executed never changes when cases are edited or deleted later. Only
open runs accept results. Results and completion appear on the activity timeline (0 XP:
executing tests is tracked, not scored, until a scoring rule is agreed, ADR 0022).
"""

import uuid
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from forge_core import activity
from forge_core.errors import ConflictError, InvalidError, NotFoundError
from testforge.models import (
    Priority,
    ResultStatus,
    Suite,
    TestCase,
    TestCaseStatus,
    TestResult,
    TestRun,
    TestRunStatus,
)
from testforge.service import get_project

MAX_CASES_PER_RUN = 2000
MAX_NOTE = 5000
SUBJECT_RUN = "tf_test_run"
STEP_OUTCOMES = {"passed", "failed", "blocked"}
_PRIORITY_ORDER = {Priority.CRITICAL: 0, Priority.HIGH: 1, Priority.MEDIUM: 2, Priority.LOW: 3}


@dataclass(frozen=True)
class RunCounts:
    total: int
    untested: int
    passed: int
    failed: int
    blocked: int
    skipped: int

    @property
    def executed(self) -> int:
        return self.total - self.untested

    @property
    def pass_rate(self) -> float | None:
        """Passed / executed (skipped excluded); None until something was executed."""
        ran = self.passed + self.failed + self.blocked
        return round(self.passed / ran, 4) if ran else None


def _counts(statuses: Counter[str], total: int) -> RunCounts:
    return RunCounts(
        total=total,
        untested=statuses.get(ResultStatus.UNTESTED, 0),
        passed=statuses.get(ResultStatus.PASSED, 0),
        failed=statuses.get(ResultStatus.FAILED, 0),
        blocked=statuses.get(ResultStatus.BLOCKED, 0),
        skipped=statuses.get(ResultStatus.SKIPPED, 0),
    )


@dataclass(frozen=True)
class RunSummary:
    run: TestRun
    counts: RunCounts


@dataclass(frozen=True)
class RunDetail:
    run: TestRun
    counts: RunCounts
    results: list[TestResult]


async def _selected_cases(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    project_id: uuid.UUID,
    *,
    case_ids: Sequence[uuid.UUID] | None,
    suite_id: uuid.UUID | None,
    statuses: Sequence[TestCaseStatus],
) -> list[TestCase]:
    query = select(TestCase).where(
        TestCase.workspace_id == workspace_id, TestCase.project_id == project_id
    )
    if case_ids is not None:
        wanted = set(case_ids)
        cases = list(await db.scalars(query.where(TestCase.id.in_(wanted))))
        if len(cases) != len(wanted):
            raise InvalidError("Some of the chosen test cases aren't in this project.")
        return cases
    if suite_id is not None:
        query = query.where(TestCase.suite_id == suite_id)
    query = query.where(TestCase.status.in_(list(statuses)))
    return list(await db.scalars(query.limit(MAX_CASES_PER_RUN + 1)))


async def create_test_run(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    project_id: uuid.UUID,
    user_id: uuid.UUID,
    *,
    name: str,
    environment: str = "",
    case_ids: Sequence[uuid.UUID] | None = None,
    suite_id: uuid.UUID | None = None,
    statuses: Sequence[TestCaseStatus] = (TestCaseStatus.READY,),
) -> RunDetail:
    """Start a run. By default it holds every ready case of the project, critical first."""
    await get_project(db, workspace_id, project_id)
    cases = await _selected_cases(
        db, workspace_id, project_id, case_ids=case_ids, suite_id=suite_id, statuses=statuses
    )
    if not cases:
        raise InvalidError(
            "No test cases match. Mark some cases ready, or choose the cases to run."
        )
    if len(cases) > MAX_CASES_PER_RUN:
        raise InvalidError(f"A run can hold at most {MAX_CASES_PER_RUN} test cases.")
    suites = {
        s.id: s.name
        for s in await db.scalars(
            select(Suite).where(Suite.workspace_id == workspace_id, Suite.project_id == project_id)
        )
    }
    cases.sort(
        key=lambda c: (
            suites.get(c.suite_id, "") if c.suite_id else "",
            _PRIORITY_ORDER[c.priority],
            c.title.lower(),
        )
    )
    run = TestRun(
        workspace_id=workspace_id,
        project_id=project_id,
        name=name.strip()[:200] or "Test run",
        environment=environment.strip()[:200],
        created_by=user_id,
    )
    db.add(run)
    await db.flush()
    for position, case in enumerate(cases, 1):
        db.add(
            TestResult(
                workspace_id=workspace_id,
                run_id=run.id,
                test_case_id=case.id,
                position=position,
                title=case.title,
                preconditions=case.preconditions,
                steps=list(case.steps),
                priority=case.priority,
                suite_name=suites.get(case.suite_id, "") if case.suite_id else "",
            )
        )
    await activity.record(
        db,
        workspace_id=workspace_id,
        user_id=user_id,
        kind="test_run.started",
        title=f"Started test run {run.name} ({len(cases)} cases)",
        subject_type=SUBJECT_RUN,
        subject_id=run.id,
        scope_id=project_id,
    )
    await db.commit()
    return await get_test_run(db, workspace_id, run.id)


async def _run(db: AsyncSession, workspace_id: uuid.UUID, run_id: uuid.UUID) -> TestRun:
    run = await db.scalar(
        select(TestRun).where(TestRun.workspace_id == workspace_id, TestRun.id == run_id)
    )
    if run is None:
        raise NotFoundError("Test run not found.")
    return run


async def get_test_run(db: AsyncSession, workspace_id: uuid.UUID, run_id: uuid.UUID) -> RunDetail:
    run = await _run(db, workspace_id, run_id)
    results = list(
        await db.scalars(
            select(TestResult)
            .where(TestResult.workspace_id == workspace_id, TestResult.run_id == run.id)
            .order_by(TestResult.position)
        )
    )
    counts = _counts(Counter(r.status for r in results), len(results))
    return RunDetail(run, counts, results)


async def list_test_runs(
    db: AsyncSession, workspace_id: uuid.UUID, project_id: uuid.UUID, *, limit: int = 50
) -> list[RunSummary]:
    await get_project(db, workspace_id, project_id)
    runs = list(
        await db.scalars(
            select(TestRun)
            .where(TestRun.workspace_id == workspace_id, TestRun.project_id == project_id)
            .order_by(TestRun.created_at.desc(), TestRun.id)
            .limit(limit)
        )
    )
    if not runs:
        return []
    rows = await db.execute(
        select(TestResult.run_id, TestResult.status, func.count())
        .where(
            TestResult.workspace_id == workspace_id,
            TestResult.run_id.in_([r.id for r in runs]),
        )
        .group_by(TestResult.run_id, TestResult.status)
    )
    per_run: dict[uuid.UUID, Counter[str]] = {r.id: Counter() for r in runs}
    for run_id, status, count in rows:
        per_run[run_id][status] = int(count)
    return [RunSummary(r, _counts(per_run[r.id], sum(per_run[r.id].values()))) for r in runs]


async def update_test_run(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    run_id: uuid.UUID,
    *,
    name: str | None = None,
    environment: str | None = None,
) -> RunDetail:
    run = await _run(db, workspace_id, run_id)
    if name is not None:
        if not name.strip():
            raise InvalidError("Give the run a name.")
        run.name = name.strip()[:200]
    if environment is not None:
        run.environment = environment.strip()[:200]
    await db.commit()
    return await get_test_run(db, workspace_id, run_id)


async def record_result(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    run_id: uuid.UUID,
    result_id: uuid.UUID,
    user_id: uuid.UUID,
    *,
    status: ResultStatus,
    note: str | None = None,
    step_results: dict[str, str] | None = None,
) -> TestResult:
    run = await _run(db, workspace_id, run_id)
    if run.status != TestRunStatus.OPEN:
        raise ConflictError("This run is completed. Reopen it to change results.")
    result = await db.scalar(
        select(TestResult).where(
            TestResult.workspace_id == workspace_id,
            TestResult.run_id == run.id,
            TestResult.id == result_id,
        )
    )
    if result is None:
        raise NotFoundError("Result not found.")
    if step_results is not None:
        known = {str(s.get("id")) for s in result.steps}
        unknown = set(step_results) - known
        if unknown:
            raise InvalidError("Some step results refer to steps that aren't in this case.")
        if not set(step_results.values()) <= STEP_OUTCOMES:
            raise InvalidError("Step results must be passed, failed or blocked.")
        result.step_results = dict(step_results)
    if note is not None:
        if len(note) > MAX_NOTE:
            raise InvalidError(f"Notes can be at most {MAX_NOTE} characters.")
        result.note = note.strip()
    previous = result.status
    result.status = status
    if status == ResultStatus.UNTESTED:
        result.executed_by, result.executed_at = None, None
    else:
        result.executed_by, result.executed_at = user_id, datetime.now(UTC)
    if status != previous and status != ResultStatus.UNTESTED:
        await activity.record(
            db,
            workspace_id=workspace_id,
            user_id=user_id,
            kind=f"result.{status.value}",
            title=f"{status.value.capitalize()}: {result.title}",
            subject_type=SUBJECT_RUN,
            subject_id=run.id,
            scope_id=run.project_id,
            details={"result_id": str(result.id)},
        )
    await db.commit()
    await db.refresh(result)
    return result


async def set_run_status(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    run_id: uuid.UUID,
    user_id: uuid.UUID,
    *,
    complete: bool,
) -> RunDetail:
    run = await _run(db, workspace_id, run_id)
    target = TestRunStatus.COMPLETED if complete else TestRunStatus.OPEN
    if run.status == target:
        raise ConflictError(f"This run is already {target.value}.")
    run.status = target
    run.completed_at = datetime.now(UTC) if complete else None
    if complete:
        detail = await get_test_run(db, workspace_id, run_id)
        c = detail.counts
        await activity.record(
            db,
            workspace_id=workspace_id,
            user_id=user_id,
            kind="test_run.completed",
            title=(
                f"Completed test run {run.name}: {c.passed} passed, {c.failed} failed, "
                f"{c.blocked} blocked, {c.untested} untested"
            ),
            subject_type=SUBJECT_RUN,
            subject_id=run.id,
            scope_id=run.project_id,
        )
    await db.commit()
    return await get_test_run(db, workspace_id, run_id)


async def delete_test_run(db: AsyncSession, workspace_id: uuid.UUID, run_id: uuid.UUID) -> None:
    run = await _run(db, workspace_id, run_id)
    await db.delete(run)
    await db.commit()
