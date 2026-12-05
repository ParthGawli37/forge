"""Defect use cases: report, edit, move through the life cycle, attach evidence, triage help.

Defects are numbered per project (DEF-1, DEF-2, ...); the project row is locked while the next
number is taken, so two reports at once can't get the same number. A defect can point at the
failed test result it came from; the result must belong to a run in the same project.
Changes appear on the activity timeline with 0 XP (ADR 0023).
"""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import ColumnElement, Select, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from forge_core import activity
from forge_core.errors import ConflictError, ForbiddenError, InvalidError, NotFoundError
from testforge.defects import evidence, lifecycle, triage
from testforge.models import (
    Defect,
    DefectAttachment,
    DefectSeverity,
    DefectStatus,
    Priority,
    Project,
    TestCase,
    TestResult,
    TestRun,
)
from testforge.service import get_project

SUBJECT = "tf_defect"
MAX_PAGE = 200
TEXT_FIELDS = ("description", "steps_to_reproduce", "expected_result", "actual_result")
MAX_TEXT = 20_000


@dataclass(frozen=True)
class DefectDetail:
    defect: Defect
    attachments: list[DefectAttachment]
    allowed: tuple[DefectStatus, ...]


def label(defect: Defect) -> str:
    return f"DEF-{defect.number}"


async def _defect(db: AsyncSession, workspace_id: uuid.UUID, defect_id: uuid.UUID) -> Defect:
    defect = await db.scalar(
        select(Defect).where(Defect.workspace_id == workspace_id, Defect.id == defect_id)
    )
    if defect is None:
        raise NotFoundError("Defect not found.")
    return defect


def _check_text(fields: dict[str, Any]) -> None:
    for name in TEXT_FIELDS:
        value = fields.get(name)
        if isinstance(value, str) and len(value) > MAX_TEXT:
            raise InvalidError(f"{name.replace('_', ' ').capitalize()} is too long.")


async def _check_links(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    project_id: uuid.UUID,
    *,
    test_case_id: uuid.UUID | None,
    test_result_id: uuid.UUID | None,
    duplicate_of_id: uuid.UUID | None,
    self_id: uuid.UUID | None = None,
) -> None:
    if test_case_id is not None:
        found = await db.scalar(
            select(TestCase.id).where(
                TestCase.workspace_id == workspace_id,
                TestCase.project_id == project_id,
                TestCase.id == test_case_id,
            )
        )
        if found is None:
            raise InvalidError("The linked test case isn't in this project.")
    if test_result_id is not None:
        found = await db.scalar(
            select(TestResult.id)
            .join(TestRun, (TestRun.workspace_id == TestResult.workspace_id)
                  & (TestRun.id == TestResult.run_id))
            .where(
                TestResult.workspace_id == workspace_id,
                TestResult.id == test_result_id,
                TestRun.project_id == project_id,
            )
        )  # fmt: skip
        if found is None:
            raise InvalidError("The linked test result isn't in this project.")
    if duplicate_of_id is not None:
        if duplicate_of_id == self_id:
            raise InvalidError("A defect can't be a duplicate of itself.")
        found = await db.scalar(
            select(Defect.id).where(
                Defect.workspace_id == workspace_id,
                Defect.project_id == project_id,
                Defect.id == duplicate_of_id,
            )
        )
        if found is None:
            raise InvalidError("The original defect isn't in this project.")


async def _flush(db: AsyncSession) -> None:
    """Flush, turning a refused assignee (not a workspace member) into a plain message."""
    try:
        await db.flush()
    except IntegrityError as exc:
        await db.rollback()
        if "assignee" in str(exc.orig):
            raise InvalidError("The assignee must be a member of this workspace.") from None
        raise


async def create_defect(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    project_id: uuid.UUID,
    user_id: uuid.UUID,
    *,
    title: str,
    description: str = "",
    steps_to_reproduce: str = "",
    expected_result: str = "",
    actual_result: str = "",
    environment: str = "",
    severity: DefectSeverity = DefectSeverity.MINOR,
    priority: Priority = Priority.MEDIUM,
    assignee_id: uuid.UUID | None = None,
    test_case_id: uuid.UUID | None = None,
    test_result_id: uuid.UUID | None = None,
    status: DefectStatus = DefectStatus.NEW,
    source: str = "manual",
    signature: str | None = None,
    commit: bool = True,
) -> DefectDetail:
    """Report a defect. With ``commit=False`` (bulk imports) it only flushes, and drafts leave
    the timeline to the caller's own summary event."""
    await get_project(db, workspace_id, project_id)
    if not title.strip():
        raise InvalidError("Give the defect a title.")
    if status not in (DefectStatus.NEW, DefectStatus.DRAFT):
        raise InvalidError("New defects start as new (or draft when proposed by an import).")
    fields = {
        "description": description,
        "steps_to_reproduce": steps_to_reproduce,
        "expected_result": expected_result,
        "actual_result": actual_result,
    }
    _check_text(fields)
    if test_result_id is not None and test_case_id is None:
        result = await db.scalar(
            select(TestResult).where(
                TestResult.workspace_id == workspace_id, TestResult.id == test_result_id
            )
        )
        test_case_id = result.test_case_id if result else None
    await _check_links(
        db,
        workspace_id,
        project_id,
        test_case_id=test_case_id,
        test_result_id=test_result_id,
        duplicate_of_id=None,
    )
    # Lock the project row so concurrent reports take distinct numbers.
    await db.scalar(
        select(Project.id)
        .where(Project.workspace_id == workspace_id, Project.id == project_id)
        .with_for_update()
    )
    number = (
        await db.scalar(select(func.max(Defect.number)).where(Defect.project_id == project_id)) or 0
    ) + 1
    defect = Defect(
        workspace_id=workspace_id,
        project_id=project_id,
        number=number,
        title=title.strip()[:300],
        environment=environment.strip()[:200],
        severity=severity,
        priority=priority,
        status=status,
        reported_by=user_id,
        assignee_id=assignee_id,
        test_case_id=test_case_id,
        test_result_id=test_result_id,
        source=source,
        signature=signature,
        **{k: v.strip() for k, v in fields.items()},
    )
    db.add(defect)
    await _flush(db)
    if not commit:
        return DefectDetail(defect, [], lifecycle.allowed(defect.status))
    await activity.record(
        db,
        workspace_id=workspace_id,
        user_id=user_id,
        kind="defect.reported" if status == DefectStatus.NEW else "defect.drafted",
        title=f"Reported {label(defect)}: {defect.title}",
        subject_type=SUBJECT,
        subject_id=defect.id,
        scope_id=project_id,
        details={"severity": severity.value},
    )
    await db.commit()
    return await get_defect(db, workspace_id, defect.id)


async def get_defect(
    db: AsyncSession, workspace_id: uuid.UUID, defect_id: uuid.UUID
) -> DefectDetail:
    defect = await _defect(db, workspace_id, defect_id)
    attachments = list(
        await db.scalars(
            select(DefectAttachment)
            .where(
                DefectAttachment.workspace_id == workspace_id,
                DefectAttachment.defect_id == defect.id,
            )
            .order_by(DefectAttachment.created_at, DefectAttachment.id)
        )
    )
    return DefectDetail(defect, attachments, lifecycle.allowed(defect.status))


def _filtered(
    workspace_id: uuid.UUID,
    project_id: uuid.UUID,
    *,
    status: list[DefectStatus] | None,
    severity: list[DefectSeverity] | None,
    assignee_id: uuid.UUID | None,
    test_result_id: uuid.UUID | None,
    q: str | None,
) -> Select[Defect]:
    query = select(Defect).where(
        Defect.workspace_id == workspace_id, Defect.project_id == project_id
    )
    if status:
        query = query.where(Defect.status.in_(status))
    if severity:
        query = query.where(Defect.severity.in_(severity))
    if assignee_id is not None:
        query = query.where(Defect.assignee_id == assignee_id)
    if test_result_id is not None:
        query = query.where(Defect.test_result_id == test_result_id)
    if q and q.strip():
        term = q.strip()
        pattern = "%" + term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        conditions: list[ColumnElement[bool]] = [Defect.title.ilike(pattern, escape="\\")]
        digits = term.upper().removeprefix("DEF-")
        if digits.isdigit() and len(digits) < 9:
            conditions.append(Defect.number == int(digits))
        query = query.where(or_(*conditions))
    return query


async def list_defects(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    project_id: uuid.UUID,
    *,
    status: list[DefectStatus] | None = None,
    severity: list[DefectSeverity] | None = None,
    assignee_id: uuid.UUID | None = None,
    test_result_id: uuid.UUID | None = None,
    q: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[Defect], int]:
    """Newest first. Filters combine with AND; q matches the title or a DEF number."""
    await get_project(db, workspace_id, project_id)
    query = _filtered(
        workspace_id,
        project_id,
        status=status,
        severity=severity,
        assignee_id=assignee_id,
        test_result_id=test_result_id,
        q=q,
    )
    total = await db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = await db.scalars(
        query.order_by(Defect.number.desc()).limit(min(limit, MAX_PAGE)).offset(offset)
    )
    return list(rows), total


async def update_defect(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    defect_id: uuid.UUID,
    user_id: uuid.UUID,
    changes: dict[str, Any],
) -> DefectDetail:
    """Edit fields other than status (status moves through ``transition``)."""
    defect = await _defect(db, workspace_id, defect_id)
    if "title" in changes:
        if not str(changes["title"] or "").strip():
            raise InvalidError("Give the defect a title.")
        changes["title"] = changes["title"].strip()[:300]
    _check_text(changes)
    await _check_links(
        db,
        workspace_id,
        defect.project_id,
        test_case_id=changes.get("test_case_id"),
        test_result_id=changes.get("test_result_id"),
        duplicate_of_id=changes.get("duplicate_of_id"),
        self_id=defect.id,
    )
    for field, value in changes.items():
        setattr(defect, field, value.strip() if isinstance(value, str) else value)
    await _flush(db)
    if "severity" in changes or "assignee_id" in changes:
        await activity.record(
            db,
            workspace_id=workspace_id,
            user_id=user_id,
            kind="defect.updated",
            title=f"Updated {label(defect)}: {defect.title}",
            subject_type=SUBJECT,
            subject_id=defect.id,
            scope_id=defect.project_id,
        )
    await db.commit()
    return await get_defect(db, workspace_id, defect_id)


async def transition(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    defect_id: uuid.UUID,
    user_id: uuid.UUID,
    *,
    to: DefectStatus,
    note: str = "",
    build: str = "",
    duplicate_of_id: uuid.UUID | None = None,
) -> DefectDetail:
    """Move a defect to the next state. ``build`` records where it was fixed or verified."""
    defect = await _defect(db, workspace_id, defect_id)
    try:
        move = lifecycle.check(defect.status, to, note=note)
    except lifecycle.TransitionError as exc:
        raise ConflictError(str(exc)) from None
    if duplicate_of_id is not None:
        if to != DefectStatus.REJECTED:
            raise InvalidError("Only a rejected defect can be marked as a duplicate.")
        await _check_links(
            db,
            workspace_id,
            defect.project_id,
            test_case_id=None,
            test_result_id=None,
            duplicate_of_id=duplicate_of_id,
            self_id=defect.id,
        )
        defect.duplicate_of_id = duplicate_of_id
    previous = defect.status
    defect.status = to
    build = build.strip()[:100]
    if to == DefectStatus.FIXED:
        defect.fixed_in, defect.verified_in = build, ""
    if to == DefectStatus.VERIFIED:
        defect.verified_in = build
    if move.reopen:
        defect.reopen_count += 1
        defect.verified_in = ""
    if note.strip():
        defect.resolution_note = note.strip()[:MAX_TEXT]
    defect.closed_at = datetime.now(UTC) if to in lifecycle.RESOLVED else None
    verb = "Reopened" if move.reopen else f"Moved {previous.value.replace('_', ' ')} to"
    detail = f" in {build}" if build and to in (DefectStatus.FIXED, DefectStatus.VERIFIED) else ""
    await activity.record(
        db,
        workspace_id=workspace_id,
        user_id=user_id,
        kind="defect.reopened" if move.reopen else f"defect.{to.value}",
        title=(
            f"Reopened {label(defect)}: {defect.title}"
            if move.reopen
            else f"{verb} {to.value.replace('_', ' ')}{detail}: {label(defect)} {defect.title}"
        ),
        subject_type=SUBJECT,
        subject_id=defect.id,
        scope_id=defect.project_id,
    )
    await db.commit()
    return await get_defect(db, workspace_id, defect_id)


async def delete_defect(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    defect_id: uuid.UUID,
    user_id: uuid.UUID,
    *,
    is_owner: bool,
) -> None:
    """Only the reporter or a workspace owner may delete; usually a defect is rejected instead."""
    defect = await _defect(db, workspace_id, defect_id)
    if not is_owner and defect.reported_by != user_id:
        raise ForbiddenError("Only the reporter or a workspace owner can delete a defect.")
    await db.delete(defect)
    await db.commit()


# ---------- evidence ----------


async def add_attachment(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    defect_id: uuid.UUID,
    user_id: uuid.UUID,
    *,
    filename: str,
    data: bytes,
) -> DefectAttachment:
    defect = await _defect(db, workspace_id, defect_id)
    try:
        item = evidence.classify(filename, data)
    except evidence.EvidenceError as exc:
        raise InvalidError(str(exc)) from None
    count = await db.scalar(
        select(func.count()).where(
            DefectAttachment.workspace_id == workspace_id, DefectAttachment.defect_id == defect.id
        )
    )
    if (count or 0) >= evidence.MAX_ATTACHMENTS:
        raise InvalidError(f"A defect can have at most {evidence.MAX_ATTACHMENTS} attachments.")
    attachment = DefectAttachment(
        workspace_id=workspace_id,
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
    db.add(attachment)
    await db.commit()
    await db.refresh(attachment)
    return attachment


async def _attachment(
    db: AsyncSession, workspace_id: uuid.UUID, defect_id: uuid.UUID, attachment_id: uuid.UUID
) -> DefectAttachment:
    attachment = await db.scalar(
        select(DefectAttachment).where(
            DefectAttachment.workspace_id == workspace_id,
            DefectAttachment.defect_id == defect_id,
            DefectAttachment.id == attachment_id,
        )
    )
    if attachment is None:
        raise NotFoundError("Attachment not found.")
    return attachment


async def read_attachment(
    db: AsyncSession, workspace_id: uuid.UUID, defect_id: uuid.UUID, attachment_id: uuid.UUID
) -> tuple[DefectAttachment, bytes]:
    attachment = await _attachment(db, workspace_id, defect_id, attachment_id)
    data = await db.scalar(
        select(DefectAttachment.data).where(DefectAttachment.id == attachment.id)
    )
    return attachment, data or b""


async def delete_attachment(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    defect_id: uuid.UUID,
    attachment_id: uuid.UUID,
    user_id: uuid.UUID,
    *,
    is_owner: bool,
) -> None:
    attachment = await _attachment(db, workspace_id, defect_id, attachment_id)
    if not is_owner and attachment.uploaded_by != user_id:
        raise ForbiddenError("Only the uploader or a workspace owner can remove evidence.")
    await db.delete(attachment)
    await db.commit()


# ---------- triage help ----------


@dataclass(frozen=True)
class DuplicateHint:
    defect: Defect
    score: float


@dataclass(frozen=True)
class TriageHint:
    severity: triage.SeveritySuggestion
    duplicates: list[DuplicateHint]


async def triage_hint(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    project_id: uuid.UUID,
    *,
    title: str,
    actual_result: str = "",
    description: str = "",
    exclude_id: uuid.UUID | None = None,
) -> TriageHint:
    """Suggest a severity and list open defects in the project that look like the same bug."""
    await get_project(db, workspace_id, project_id)
    severity = triage.suggest_severity(title, actual_result, description)
    rows = list(
        await db.scalars(
            select(Defect)
            .where(
                Defect.workspace_id == workspace_id,
                Defect.project_id == project_id,
                Defect.status.in_(list(lifecycle.ACTIVE | {DefectStatus.DEFERRED})),
            )
            .order_by(Defect.number.desc())
            .limit(500)
        )
    )
    by_id = {d.id: d for d in rows if d.id != exclude_id}
    text = f"{title} {actual_result}"
    candidates = triage.likely_duplicates(
        text, ((d.id, f"{d.title} {d.actual_result}") for d in by_id.values())
    )
    return TriageHint(severity, [DuplicateHint(by_id[c.key], c.score) for c in candidates])
