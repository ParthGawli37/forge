"""Defects over HTTP: report, list and filter, edit, move through the life cycle, evidence."""

import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, File, Query, Response, UploadFile, status
from pydantic import BaseModel, ConfigDict, Field

from forge_app import limits
from forge_app.platform.auth.dependencies import DbSession
from forge_app.platform.workspaces.context import WorkspaceCtx
from testforge import defect_service
from testforge.defects import evidence
from testforge.models import AttachmentKind, DefectSeverity, DefectStatus, Priority

router = APIRouter(prefix="/w/{workspace_id}", tags=["defects"])


class AttachmentRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    kind: AttachmentKind
    filename: str
    size_bytes: int
    width: int | None
    height: int | None
    uploaded_by: uuid.UUID | None
    created_at: datetime


class DefectSummaryRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    project_id: uuid.UUID
    number: int
    key: str
    title: str
    severity: DefectSeverity
    priority: Priority
    status: DefectStatus
    assignee_id: uuid.UUID | None
    reported_by: uuid.UUID | None
    test_result_id: uuid.UUID | None
    duplicate_of_id: uuid.UUID | None
    source: str
    reopen_count: int
    created_at: datetime
    updated_at: datetime


class DefectRead(DefectSummaryRead):
    description: str
    steps_to_reproduce: str
    expected_result: str
    actual_result: str
    environment: str
    test_case_id: uuid.UUID | None
    signature: str | None
    fixed_in: str
    verified_in: str
    resolution_note: str
    closed_at: datetime | None
    allowed_transitions: list[DefectStatus]
    attachments: list[AttachmentRead]


class DefectPage(BaseModel):
    items: list[DefectSummaryRead]
    total: int
    limit: int
    offset: int


_TEXT = Field(default="", max_length=20_000)


class DefectCreate(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    description: str = _TEXT
    steps_to_reproduce: str = _TEXT
    expected_result: str = _TEXT
    actual_result: str = _TEXT
    environment: str = Field(default="", max_length=200)
    severity: DefectSeverity = DefectSeverity.MINOR
    priority: Priority = Priority.MEDIUM
    assignee_id: uuid.UUID | None = None
    test_case_id: uuid.UUID | None = None
    test_result_id: uuid.UUID | None = None


class DefectUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=300)
    description: str | None = Field(default=None, max_length=20_000)
    steps_to_reproduce: str | None = Field(default=None, max_length=20_000)
    expected_result: str | None = Field(default=None, max_length=20_000)
    actual_result: str | None = Field(default=None, max_length=20_000)
    environment: str | None = Field(default=None, max_length=200)
    severity: DefectSeverity | None = None
    priority: Priority | None = None
    assignee_id: uuid.UUID | None = None
    test_case_id: uuid.UUID | None = None


class TransitionBody(BaseModel):
    to: DefectStatus
    note: str = Field(default="", max_length=20_000)
    build: str = Field(default="", max_length=100)
    duplicate_of_id: uuid.UUID | None = None


class TriageBody(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    actual_result: str = Field(default="", max_length=20_000)
    description: str = Field(default="", max_length=20_000)
    exclude_id: uuid.UUID | None = None


class DuplicateRead(BaseModel):
    id: uuid.UUID
    key: str
    title: str
    status: DefectStatus
    score: float


class TriageRead(BaseModel):
    severity: DefectSeverity
    reasons: list[str]
    duplicates: list[DuplicateRead]


_NOT_NULL = {"title", "description", "steps_to_reproduce", "expected_result", "actual_result",
             "environment", "severity", "priority"}  # fmt: skip


def _read(detail: defect_service.DefectDetail) -> DefectRead:
    d = detail.defect
    return DefectRead(
        **{
            name: getattr(d, name)
            for name in DefectRead.model_fields
            if name not in {"key", "allowed_transitions", "attachments"}
        },
        key=defect_service.label(d),
        allowed_transitions=list(detail.allowed),
        attachments=[AttachmentRead.model_validate(a) for a in detail.attachments],
    )


def _list_item(d: object) -> DefectSummaryRead:
    fields = {n: getattr(d, n) for n in DefectSummaryRead.model_fields if n != "key"}
    return DefectSummaryRead(**fields, key=f"DEF-{fields['number']}")


@router.get("/projects/{project_id}/defects", response_model=DefectPage)
async def list_defects(
    ctx: WorkspaceCtx,
    db: DbSession,
    project_id: uuid.UUID,
    status_: Annotated[list[DefectStatus] | None, Query(alias="status")] = None,
    severity: Annotated[list[DefectSeverity] | None, Query()] = None,
    assignee_id: uuid.UUID | None = None,
    test_result_id: uuid.UUID | None = None,
    q: Annotated[str | None, Query(max_length=200)] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> DefectPage:
    rows, total = await defect_service.list_defects(
        db,
        ctx.workspace_id,
        project_id,
        status=status_,
        severity=severity,
        assignee_id=assignee_id,
        test_result_id=test_result_id,
        q=q,
        limit=limit,
        offset=offset,
    )
    return DefectPage(items=[_list_item(d) for d in rows], total=total, limit=limit, offset=offset)


@router.post(
    "/projects/{project_id}/defects", response_model=DefectRead, status_code=status.HTTP_201_CREATED
)
async def create_defect(
    ctx: WorkspaceCtx, db: DbSession, project_id: uuid.UUID, body: DefectCreate
) -> DefectRead:
    detail = await defect_service.create_defect(
        db, ctx.workspace_id, project_id, ctx.user.id, **body.model_dump()
    )
    return _read(detail)


@router.post("/projects/{project_id}/defects/triage", response_model=TriageRead)
async def triage_defect(
    ctx: WorkspaceCtx, db: DbSession, project_id: uuid.UUID, body: TriageBody
) -> TriageRead:
    """Suggest a severity (with reasons) and list open defects that look like the same bug."""
    hint = await defect_service.triage_hint(db, ctx.workspace_id, project_id, **body.model_dump())
    return TriageRead(
        severity=hint.severity.severity,
        reasons=list(hint.severity.reasons),
        duplicates=[
            DuplicateRead(
                id=h.defect.id,
                key=defect_service.label(h.defect),
                title=h.defect.title,
                status=h.defect.status,
                score=h.score,
            )
            for h in hint.duplicates
        ],
    )


@router.get("/defects/{defect_id}", response_model=DefectRead)
async def get_defect(ctx: WorkspaceCtx, db: DbSession, defect_id: uuid.UUID) -> DefectRead:
    return _read(await defect_service.get_defect(db, ctx.workspace_id, defect_id))


@router.patch("/defects/{defect_id}", response_model=DefectRead)
async def update_defect(
    ctx: WorkspaceCtx, db: DbSession, defect_id: uuid.UUID, body: DefectUpdate
) -> DefectRead:
    changes = body.model_dump(exclude_unset=True)
    changes = {k: v for k, v in changes.items() if not (k in _NOT_NULL and v is None)}
    detail = await defect_service.update_defect(
        db, ctx.workspace_id, defect_id, ctx.user.id, changes
    )
    return _read(detail)


@router.post("/defects/{defect_id}/transition", response_model=DefectRead)
async def transition_defect(
    ctx: WorkspaceCtx, db: DbSession, defect_id: uuid.UUID, body: TransitionBody
) -> DefectRead:
    detail = await defect_service.transition(
        db, ctx.workspace_id, defect_id, ctx.user.id, **body.model_dump()
    )
    return _read(detail)


@router.delete("/defects/{defect_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_defect(ctx: WorkspaceCtx, db: DbSession, defect_id: uuid.UUID) -> Response:
    await defect_service.delete_defect(
        db, ctx.workspace_id, defect_id, ctx.user.id, is_owner=ctx.is_owner
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


EvidenceFile = Annotated[UploadFile, File(description="PNG screenshot (5 MB) or UTF-8 log (64 KB)")]


@router.post(
    "/defects/{defect_id}/attachments",
    response_model=AttachmentRead,
    status_code=status.HTTP_201_CREATED,
)
async def add_attachment(
    ctx: WorkspaceCtx, db: DbSession, defect_id: uuid.UUID, file: EvidenceFile
) -> AttachmentRead:
    limits.uploads_by_user.hit(str(ctx.user.id))
    data = await file.read(evidence.MAX_IMAGE_BYTES + 1)
    attachment = await defect_service.add_attachment(
        db, ctx.workspace_id, defect_id, ctx.user.id, filename=file.filename or "", data=data
    )
    return AttachmentRead.model_validate(attachment)


@router.get(
    "/defects/{defect_id}/attachments/{attachment_id}",
    response_class=Response,
    responses={200: {"content": {"image/png": {}, "text/plain": {}}, "description": "The file"}},
)
async def read_attachment(
    ctx: WorkspaceCtx, db: DbSession, defect_id: uuid.UUID, attachment_id: uuid.UUID
) -> Response:
    attachment, data = await defect_service.read_attachment(
        db, ctx.workspace_id, defect_id, attachment_id
    )
    image = attachment.kind == AttachmentKind.IMAGE
    disposition = "inline" if image else "attachment"
    return Response(
        content=data,
        media_type="image/png" if image else "text/plain; charset=utf-8",
        headers={
            "Content-Disposition": f'{disposition}; filename="{attachment.filename}"',
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "default-src 'none'; sandbox",
        },
    )


@router.delete(
    "/defects/{defect_id}/attachments/{attachment_id}", status_code=status.HTTP_204_NO_CONTENT
)
async def delete_attachment(
    ctx: WorkspaceCtx, db: DbSession, defect_id: uuid.UUID, attachment_id: uuid.UUID
) -> Response:
    await defect_service.delete_attachment(
        db, ctx.workspace_id, defect_id, attachment_id, ctx.user.id, is_owner=ctx.is_owner
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
