"""Import forge-agent runs as a completed test run and propose draft defects (QA2, ADR 0036).

Each scenario run becomes one result whose steps are the scenario's steps, with per-step
outcomes. A failed run becomes a draft defect with the failing step's screenshot and the page
evidence (console errors, page errors, failed requests) attached, deduplicated by signature
like the Playwright import (ADR 0024). Drafts are reviewed with the same decision endpoint.
"""

import posixpath
import uuid
from collections import Counter
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from forge_core import activity
from forge_core.errors import InvalidError
from forge_core.runtime.service import audit
from testforge import defect_service
from testforge.agentrun import drafts as drafting
from testforge.agentrun.report import AgentReportError, AgentRun, AgentUpload, parse
from testforge.defects import evidence
from testforge.models import (
    Defect,
    DefectAttachment,
    DefectStatus,
    Priority,
    Project,
    ResultStatus,
    TestResult,
    TestRun,
    TestRunStatus,
)
from testforge.playwright_service import OPEN_FOR_DUPLICATES, ImportOutcome, _counts
from testforge.service import get_project

SOURCE = "forge-agent"
MAX_DRAFTS = 50
STEP_OUTCOME = {"passed": "passed", "failed": "failed", "skipped": "blocked"}


def result_status(run: AgentRun) -> ResultStatus:
    if run.status == "passed":
        return ResultStatus.PASSED
    if run.status == "skipped":
        return ResultStatus.SKIPPED
    return ResultStatus.FAILED


async def import_runs(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    project_id: uuid.UUID,
    user_id: uuid.UUID,
    data: bytes,
    *,
    run_name: str = "",
    environment: str = "",
    build_label: str = "",
) -> ImportOutcome:
    """Parse, store the run and its results, and propose one draft per new failure."""
    await get_project(db, workspace_id, project_id)
    try:
        upload = parse(data)
    except AgentReportError as exc:
        raise InvalidError(str(exc)) from None
    # Lock the project before any insert, as defect numbering does, so two imports that both
    # draft defects queue up instead of deadlocking; the hash check below then sees the other.
    await db.scalar(
        select(Project.id)
        .where(Project.workspace_id == workspace_id, Project.id == project_id)
        .with_for_update()
    )
    existing = await db.scalar(
        select(TestRun).where(
            TestRun.workspace_id == workspace_id,
            TestRun.project_id == project_id,
            TestRun.file_sha256 == upload.sha256,
        )
    )
    if existing is not None:
        return ImportOutcome(existing, created=False, counts=await _counts(db, existing))

    starts = [r.started_at for r in upload.runs if r.started_at]
    started_at = min(starts) if starts else None
    default = "Agent run" if len(upload.runs) > 1 else upload.runs[0].scenario
    name = (
        run_name.strip()[:200]
        or (f"{default} {started_at:%Y-%m-%d %H:%M}" if started_at else default)[:200]
    )
    durations = [r.duration_ms for r in upload.runs if r.duration_ms is not None]
    run = TestRun(
        workspace_id=workspace_id,
        project_id=project_id,
        name=name,
        environment=environment.strip()[:200],
        status=TestRunStatus.COMPLETED,
        completed_at=datetime.now(UTC),
        created_by=user_id,
        source=SOURCE,
        tool_version="",
        build_label=build_label.strip()[:100],
        started_at=started_at,
        duration_ms=sum(durations) if durations else None,
        flaky=0,
        file_sha256=upload.sha256,
    )
    db.add(run)
    await db.flush()
    outcome = ImportOutcome(run, created=True, warnings=list(upload.warnings))
    rows = [_result(agent_run, run, position) for position, agent_run in enumerate(upload.runs, 1)]
    db.add_all(rows)
    await db.flush()
    outcome.counts = Counter(str(r.status) for r in rows)
    await _propose(db, upload, rows, run, user_id, outcome)
    await activity.record(
        db,
        workspace_id=workspace_id,
        user_id=user_id,
        kind="test_run.imported",
        title=(
            f"Imported agent run {run.name}: {outcome.counts['passed']} passed, "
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
            "source": SOURCE,
            "sha256": upload.sha256,
            "tests": len(rows),
            "drafts": outcome.drafts_created,
        },
    )
    await db.commit()
    await db.refresh(run)
    return outcome


def _result(agent_run: AgentRun, run: TestRun, position: int) -> TestResult:
    steps = [
        {"id": str(uuid.uuid4()), "action": s.description, "expected": ""} for s in agent_run.steps
    ]
    outcomes = {
        step["id"]: STEP_OUTCOME[s.status] for step, s in zip(steps, agent_run.steps, strict=True)
    }
    failed = agent_run.failed_step
    note = ""
    if failed is not None:
        note = f"Step {failed.index} failed: {failed.description}\n{failed.error}".strip()
    shots = [
        {
            "name": f"step {s.index}",
            "content_type": "image/png",
            "path": posixpath.join(agent_run.folder, s.screenshot)[:500],
        }
        for s in agent_run.steps
        if s.screenshot
    ][:20]
    return TestResult(
        workspace_id=run.workspace_id,
        run_id=run.id,
        test_case_id=None,
        position=position,
        title=agent_run.scenario[:300],
        preconditions="",
        steps=steps,
        step_results=outcomes,
        priority=Priority.MEDIUM,
        suite_name=agent_run.folder[:200],
        status=result_status(agent_run),
        note=note[:5000],
        executed_by=None,
        executed_at=agent_run.started_at,
        # one identity per scenario, so passes and failures share a flakiness history
        external_id=f"forge-agent:{agent_run.scenario}"[:200],
        location=(failed.location if failed else "")[:300],
        browser=agent_run.driver[:100],
        duration_ms=agent_run.duration_ms,
        retries=0,
        flaky=False,
        signature=drafting.signature(agent_run),
        attachments=shots,
    )


async def _propose(
    db: AsyncSession,
    upload: AgentUpload,
    rows: list[TestResult],
    run: TestRun,
    user_id: uuid.UUID,
    outcome: ImportOutcome,
) -> None:
    failures: dict[str, tuple[AgentRun, TestResult]] = {}
    for agent_run, row in zip(upload.runs, rows, strict=True):
        if row.signature and row.signature not in failures:
            failures[row.signature] = (agent_run, row)
    outcome.failure_groups = len(failures)
    known: dict[str | None, Defect] = {}
    for d in await db.scalars(
        select(Defect).where(
            Defect.workspace_id == run.workspace_id,
            Defect.project_id == run.project_id,
            Defect.signature.in_(list(failures) or [""]),
            Defect.status.in_([DefectStatus.DRAFT, *OPEN_FOR_DUPLICATES]),
        )
    ):
        # A waiting draft wins over an open defect with the same signature.
        if d.signature not in known or d.status == DefectStatus.DRAFT:
            known[d.signature] = d
    pending = []
    for sig, (agent_run, row) in failures.items():
        match = known.get(sig)
        if match is not None and match.status == DefectStatus.DRAFT:
            outcome.already_proposed += 1
            continue
        pending.append((sig, agent_run, row, match))
    outcome.over_cap = max(0, len(pending) - MAX_DRAFTS)
    for sig, agent_run, row, match in pending[:MAX_DRAFTS]:
        text = drafting.draft_for(agent_run, run_name=run.name, environment=run.environment)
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
            severity=text.severity,
            priority=text.priority,
            environment=run.environment,
            test_result_id=row.id,
            status=DefectStatus.DRAFT,
            source=SOURCE,
            signature=sig,
            commit=False,
        )
        if match is not None:
            detail.defect.duplicate_of_id = match.id
        _attach_evidence(db, detail.defect, agent_run, user_id, outcome)
        outcome.drafts_created += 1


def _evidence_files(agent_run: AgentRun) -> list[tuple[str, bytes]]:
    """The failing step's screenshot (else the last one before it) and the page evidence log."""
    failed = agent_run.failed_step
    files: list[tuple[str, bytes]] = []
    candidates = [
        s
        for s in agent_run.steps
        if s.screenshot in agent_run.shots and failed and s.index <= failed.index
    ]
    if candidates:
        shot = candidates[-1].screenshot
        files.append((posixpath.basename(shot), agent_run.shots[shot]))
    log = drafting.evidence_log(agent_run)
    if log:
        data = log.encode()[: evidence.MAX_LOG_BYTES]
        files.append(("page-evidence.log", data.decode("utf-8", "ignore").encode()))
    return files


def _attach_evidence(
    db: AsyncSession,
    defect: Defect,
    agent_run: AgentRun,
    user_id: uuid.UUID,
    outcome: ImportOutcome,
) -> None:
    for filename, data in _evidence_files(agent_run):
        if filename.endswith(".png") and not data.startswith(evidence.PNG_SIGNATURE):
            outcome.warnings.append(f"{agent_run.scenario}: {filename} isn't a PNG; not attached.")
            continue
        try:
            item = evidence.classify(filename, data)
        except evidence.EvidenceError as exc:
            outcome.warnings.append(f"{agent_run.scenario}: {filename} not attached ({exc})")
            continue
        db.add(
            DefectAttachment(
                workspace_id=defect.workspace_id,
                defect_id=defect.id,
                kind=item.kind,
                filename=item.filename,
                size_bytes=len(item.data),
                sha256=item.sha256,
                width=item.width,
                height=item.height,
                data=item.data,
                uploaded_by=user_id,
            )
        )
