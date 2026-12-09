"""Import a Playwright report as a completed test run and propose draft defects for review.

Drafts are defects in the ``draft`` state: they don't appear in active lists or metrics until a
person approves them (draft -> new) or rejects them, alone or with a merge into an existing
defect. Every decision is written to the FORGE CORE audit log (ADR 0024).
"""

import uuid
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Literal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from forge_core import activity
from forge_core.errors import ConflictError, InvalidError, NotFoundError
from forge_core.runtime.service import audit
from testforge import defect_service
from testforge.defects import lifecycle
from testforge.models import (
    Defect,
    DefectStatus,
    Priority,
    ResultStatus,
    TestResult,
    TestRun,
    TestRunStatus,
)
from testforge.playwright import drafts as drafting
from testforge.playwright.report import ParsedReport, ParsedTest, ReportError, parse
from testforge.service import get_project
from testforge.xunit import report as xunit

SOURCE = "playwright"
MAX_DECISIONS = 200
OPEN_FOR_DUPLICATES = [*lifecycle.ACTIVE, DefectStatus.DEFERRED]


def result_status(test: ParsedTest) -> ResultStatus:
    if test.outcome == "skipped" or test.final_status == "skipped":
        return ResultStatus.SKIPPED
    if test.outcome in {"expected", "flaky"}:
        return ResultStatus.PASSED
    if test.final_status == "interrupted":
        return ResultStatus.BLOCKED
    return ResultStatus.FAILED


@dataclass
class ImportOutcome:
    run: TestRun
    created: bool
    counts: Counter[str] = field(default_factory=Counter)
    flaky: int = 0
    failure_groups: int = 0
    drafts_created: int = 0
    already_proposed: int = 0
    over_cap: int = 0
    warnings: list[str] = field(default_factory=list)


async def _counts(db: AsyncSession, run: TestRun) -> Counter[str]:
    statuses = await db.scalars(
        select(TestResult.status).where(
            TestResult.workspace_id == run.workspace_id, TestResult.run_id == run.id
        )
    )
    return Counter(str(s) for s in statuses)


async def import_report(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    project_id: uuid.UUID,
    user_id: uuid.UUID,
    data: bytes,
    *,
    run_name: str = "",
    environment: str = "",
    build_label: str = "",
    kind: Literal["playwright", "xunit"] = "playwright",
) -> ImportOutcome:
    """Parse, store the run and results, and propose one draft per new failure signature.
    ``xunit`` reads JUnit XML, TestNG and Robot Framework results (QA5, ADR 0038)."""
    await get_project(db, workspace_id, project_id)
    try:
        report = parse(data) if kind == "playwright" else xunit.parse(data)
    except ReportError as exc:
        raise InvalidError(str(exc)) from None
    source = SOURCE if kind == "playwright" else _source(report.tool)
    existing = await db.scalar(
        select(TestRun).where(
            TestRun.workspace_id == workspace_id,
            TestRun.project_id == project_id,
            TestRun.file_sha256 == report.sha256,
        )
    )
    if existing is not None:
        return ImportOutcome(existing, created=False, counts=await _counts(db, existing))

    name = (
        run_name.strip()[:200]
        or (
            f"{report.tool} run {report.started_at:%Y-%m-%d %H:%M}"
            if report.started_at
            else f"{report.tool} run"
        )[:200]
    )
    run = TestRun(
        workspace_id=workspace_id,
        project_id=project_id,
        name=name,
        environment=environment.strip()[:200],
        status=TestRunStatus.COMPLETED,
        completed_at=datetime.now(UTC),
        created_by=user_id,
        source=source,
        tool_version=report.tool_version,
        build_label=build_label.strip()[:100],
        started_at=report.started_at,
        duration_ms=report.duration_ms,
        flaky=sum(1 for t in report.tests if t.outcome == "flaky"),
        file_sha256=report.sha256,
    )
    db.add(run)
    await db.flush()
    outcome = ImportOutcome(run, created=True, flaky=run.flaky, warnings=list(report.warnings))
    rows = _results(report, run)
    db.add_all(rows)
    await db.flush()
    outcome.counts = Counter(str(r.status) for r in rows)
    first_result: dict[str | None, TestResult] = {
        r.signature: r for r in rows if r.signature and r.status == ResultStatus.FAILED
    }
    await _propose(db, report, run, user_id, first_result, outcome)
    await activity.record(
        db,
        workspace_id=workspace_id,
        user_id=user_id,
        kind="test_run.imported",
        title=(
            f"Imported {report.tool} run {run.name}: {outcome.counts['passed']} passed, "
            f"{outcome.counts['failed']} failed, {outcome.drafts_created} draft defect(s)"
        ),
        subject_type="tf_test_run",
        subject_id=run.id,
        scope_id=project_id,
    )
    audit(
        db,
        workspace_id,
        user_id,
        "import.created",
        "tf_test_run",
        run.id,
        {
            "source": source,
            "sha256": report.sha256,
            "tests": len(rows),
            "drafts": outcome.drafts_created,
        },
    )
    await db.commit()
    await db.refresh(run)
    return outcome


def _source(tool: str) -> str:
    """Where a run came from, as stored on the run and its drafts (at most 20 characters)."""
    if " + " in tool:
        return "xunit"
    return {"JUnit XML": "junit", "TestNG": "testng", "Robot Framework": "robot"}.get(tool, "xunit")


def _results(report: ParsedReport, run: TestRun) -> list[TestResult]:
    rows = []
    for position, test in enumerate(report.tests, 1):
        status = result_status(test)
        important = bool(set(test.tags) & drafting.IMPORTANT_TAGS)
        note = ""
        if test.error and status in (ResultStatus.FAILED, ResultStatus.BLOCKED):
            note = test.error.message
        elif test.outcome == "flaky":
            note = f"Flaky: passed on retry {test.retries}."
        location = test.error.location if test.error and test.error.location else ""
        if not location and test.file:
            location = test.file + (f":{test.line}" if test.line else "")
        title = " > ".join(test.title_path[1:] or test.title_path)
        rows.append(
            TestResult(
                workspace_id=run.workspace_id,
                run_id=run.id,
                test_case_id=None,
                position=position,
                title=title[:300],
                preconditions="",
                steps=[],
                priority=Priority.HIGH if important else Priority.MEDIUM,
                suite_name=test.file[:200],
                status=status,
                note=note[:5000],
                executed_by=None,
                executed_at=report.started_at,
                external_id=test.external_id,
                location=location[:300],
                browser=test.project,
                duration_ms=test.duration_ms,
                retries=test.retries,
                flaky=test.outcome == "flaky",
                signature=drafting.signature(test) if test.is_failure else None,
                attachments=list(test.attachments),
            )
        )
    return rows


async def _propose(
    db: AsyncSession,
    report: ParsedReport,
    run: TestRun,
    user_id: uuid.UUID,
    first_result: dict[str | None, TestResult],
    outcome: ImportOutcome,
) -> None:
    groups = drafting.group_failures(report.tests)
    outcome.failure_groups = len(groups)
    known = {
        d.signature: d
        for d in await db.scalars(
            select(Defect).where(
                Defect.workspace_id == run.workspace_id,
                Defect.project_id == run.project_id,
                Defect.signature.in_([g.signature for g in groups] or [""]),
                Defect.status.in_([DefectStatus.DRAFT, *OPEN_FOR_DUPLICATES]),
            )
        )
    }
    texts: list[tuple[str | None, drafting.DraftText, Defect | None]] = []
    for group in groups:
        match = known.get(group.signature)
        if match is not None and match.status == DefectStatus.DRAFT:
            outcome.already_proposed += 1
            continue
        text = drafting.draft_for(
            group,
            run_name=run.name,
            environment=run.environment,
            version=report.tool_version,
            tool=report.tool,
        )
        texts.append((group.signature, text, match))
    if not report.tests and report.global_errors:
        texts.append(
            (
                None,
                drafting.global_error_draft(report.global_errors, version=report.tool_version),
                None,
            )
        )
    outcome.over_cap = max(0, len(texts) - drafting.MAX_DRAFTS)
    for sig, text, match in texts[: drafting.MAX_DRAFTS]:
        result = first_result.get(sig)
        detail = await defect_service.create_defect(
            db,
            run.workspace_id,
            run.project_id,
            user_id,
            title=text.title,
            description=text.description,
            steps_to_reproduce=text.steps_to_reproduce,
            expected_result=text.expected_result,
            actual_result=text.actual_result,
            environment=run.environment,
            severity=text.severity,
            priority=text.priority,
            test_result_id=result.id if result else None,
            status=DefectStatus.DRAFT,
            source=run.source,
            signature=sig,
            commit=False,
        )
        if match is not None:
            # A suggestion only: the reviewer chooses merge or a new defect.
            detail.defect.duplicate_of_id = match.id
        outcome.drafts_created += 1


# ---------- review ----------

Decision = Literal["approve", "reject", "merge"]
AUDIT_ACTION = {"approve": "draft.approved", "reject": "draft.rejected", "merge": "draft.merged"}


@dataclass(frozen=True)
class DecisionItem:
    id: uuid.UUID
    decision: Decision
    merge_into: uuid.UUID | None = None


@dataclass(frozen=True)
class DecisionOutcome:
    approved: list[Defect]
    rejected: list[Defect]
    merged: list[Defect]


async def decide_drafts(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    project_id: uuid.UUID,
    user_id: uuid.UUID,
    items: Sequence[DecisionItem],
) -> DecisionOutcome:
    """Approve, reject or merge drafts in one transaction. Already-decided drafts are a 409."""
    await get_project(db, workspace_id, project_id)
    if not items or len(items) > MAX_DECISIONS:
        raise InvalidError(f"Decide between 1 and {MAX_DECISIONS} drafts at a time.")
    ids = [i.id for i in items]
    if len(set(ids)) != len(ids):
        raise InvalidError("Each draft can be decided once.")
    drafts = {
        d.id: d
        for d in await db.scalars(
            select(Defect)
            .where(
                Defect.workspace_id == workspace_id,
                Defect.project_id == project_id,
                Defect.id.in_(ids),
            )
            .with_for_update()
        )
    }
    if len(drafts) != len(ids):
        raise NotFoundError("Some drafts aren't in this project.")
    decided = [d for d in drafts.values() if d.status != DefectStatus.DRAFT]
    if decided:
        keys = ", ".join(defect_service.label(d) for d in decided)
        raise ConflictError(f"Already decided: {keys}. Reload to see the latest.")
    approved: list[Defect] = []
    rejected: list[Defect] = []
    merged: list[Defect] = []
    for item in items:
        draft = drafts[item.id]
        if item.decision == "approve":
            draft.status = DefectStatus.NEW
            draft.duplicate_of_id = None
            approved.append(draft)
        elif item.decision == "reject":
            draft.status = DefectStatus.REJECTED
            draft.duplicate_of_id = None
            draft.resolution_note = "Rejected in import review."
            draft.closed_at = datetime.now(UTC)
            rejected.append(draft)
        else:
            target_id = item.merge_into or draft.duplicate_of_id
            target = await _merge_target(db, workspace_id, project_id, target_id, set(ids))
            draft.status = DefectStatus.REJECTED
            draft.duplicate_of_id = target.id
            draft.resolution_note = f"Merged into {defect_service.label(target)} in import review."
            draft.closed_at = datetime.now(UTC)
            merged.append(draft)
        audit(
            db,
            workspace_id,
            user_id,
            AUDIT_ACTION[item.decision],
            "tf_defect",
            draft.id,
            {"duplicate_of": str(draft.duplicate_of_id) if draft.duplicate_of_id else None},
        )
    await activity.record(
        db,
        workspace_id=workspace_id,
        user_id=user_id,
        kind="defect.drafts_decided",
        title=(
            f"Reviewed {len(items)} draft defect(s): {len(approved)} approved, "
            f"{len(merged)} merged, {len(rejected)} rejected"
        ),
        subject_type=defect_service.SUBJECT,
        subject_id=items[0].id,
        scope_id=project_id,
    )
    await db.commit()
    return DecisionOutcome(approved, rejected, merged)


async def _merge_target(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    project_id: uuid.UUID,
    target_id: uuid.UUID | None,
    deciding: set[uuid.UUID],
) -> Defect:
    if target_id is None:
        raise InvalidError("Choose the defect to merge into.")
    target = await db.scalar(
        select(Defect).where(
            Defect.workspace_id == workspace_id,
            Defect.project_id == project_id,
            Defect.id == target_id,
        )
    )
    if target is None or target.id in deciding or target.status == DefectStatus.DRAFT:
        raise InvalidError("Merge into an existing defect in this project, not a draft.")
    return target
