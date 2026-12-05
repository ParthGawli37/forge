"""File import and export over HTTP. Uploads are read into memory with a hard size cap and
never stored; the browser sends the file again to commit after the preview."""

import json
import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, File, Form, Query, Response, UploadFile, status
from pydantic import BaseModel

from forge_app import limits
from forge_app.platform.auth.dependencies import DbSession
from forge_app.platform.workspaces.context import WorkspaceCtx
from forge_core.activity import service as activity
from testforge import transfer_service
from testforge.models import Priority, TestCaseStatus
from testforge.transfer import (
    EXPORT_FORMATS,
    FIELDS,
    MAX_UPLOAD_BYTES,
    Table,
    TransferError,
    read_table,
)
from testforge.transfer import suggest_mapping as suggest

router = APIRouter(prefix="/w/{workspace_id}/projects/{project_id}", tags=["transfer"])

PREVIEW_CASES = 50
SAMPLE_ROWS = 5
ExportFormat = Literal["xlsx", "csv", "pdf", "docx"]


class PreviewStep(BaseModel):
    action: str
    expected: str


class PreviewCase(BaseModel):
    row: int
    title: str
    preconditions: str
    steps: list[PreviewStep]
    priority: Priority
    status: TestCaseStatus
    suite: str


class IssueRead(BaseModel):
    row: int
    message: str
    blocking: bool


class ImportPreviewRead(BaseModel):
    filename: str
    sheet: str | None
    headers: list[str]
    sample_rows: list[list[str]]
    fields: list[str]
    mapping: dict[str, int | None]
    total_cases: int
    total_steps: int
    cases: list[PreviewCase]
    issues: list[IssueRead]
    new_suites: list[str]
    existing_suites: list[str]
    can_import: bool


class ImportResultRead(BaseModel):
    created: int
    suites_created: int


async def _table(file: UploadFile) -> tuple[str, Table]:
    data = await file.read(MAX_UPLOAD_BYTES + 1)
    name = (file.filename or "upload").rsplit("/", 1)[-1].rsplit("\\", 1)[-1]
    return name, read_table(name, data)


def _mapping(raw: str | None, table: Table) -> dict[str, int | None]:
    if not raw:
        return suggest(table.headers)
    try:
        value = json.loads(raw)
    except json.JSONDecodeError:
        raise TransferError("The column mapping isn't valid JSON.") from None
    if not isinstance(value, dict) or not all(
        isinstance(k, str) and (v is None or (isinstance(v, int) and not isinstance(v, bool)))
        for k, v in value.items()
    ):
        raise TransferError("The column mapping must map field names to column numbers.")
    return value


UploadField = Annotated[UploadFile, File(description=".xlsx or .csv, at most 5 MB")]
MappingField = Annotated[
    str | None, Form(max_length=2000, description='JSON, e.g. {"title": 0, "steps": 2}')
]


@router.post("/imports/preview", response_model=ImportPreviewRead)
async def preview_import(
    ctx: WorkspaceCtx,
    db: DbSession,
    project_id: uuid.UUID,
    file: UploadField,
    mapping: MappingField = None,
) -> ImportPreviewRead:
    """Read the file, guess (or apply) the column mapping, and show what would be created."""
    limits.uploads_by_user.hit(str(ctx.user.id))
    name, table = await _table(file)
    chosen = _mapping(mapping, table)
    preview = await transfer_service.preview_import(db, ctx.workspace_id, project_id, table, chosen)
    result = preview.result
    return ImportPreviewRead(
        filename=name,
        sheet=table.sheet,
        headers=table.headers,
        sample_rows=table.rows[:SAMPLE_ROWS],
        fields=list(FIELDS),
        mapping=chosen,
        total_cases=len(result.cases),
        total_steps=sum(len(c.steps) for c in result.cases),
        cases=[
            PreviewCase(
                row=c.row,
                title=c.title,
                preconditions=c.preconditions,
                steps=[PreviewStep(**s) for s in c.steps],
                priority=c.priority,
                status=c.status,
                suite=c.suite,
            )
            for c in result.cases[:PREVIEW_CASES]
        ],
        issues=[
            IssueRead(row=i.row, message=i.message, blocking=i.blocking) for i in result.issues
        ],
        new_suites=preview.new_suites,
        existing_suites=preview.existing_suites,
        can_import=not result.blocking,
    )


@router.post("/imports", response_model=ImportResultRead, status_code=status.HTTP_201_CREATED)
async def commit_import(
    ctx: WorkspaceCtx,
    db: DbSession,
    project_id: uuid.UUID,
    file: UploadField,
    mapping: Annotated[str, Form(max_length=2000)],
) -> ImportResultRead:
    """Create every case from the file with the confirmed mapping, or nothing at all."""
    limits.uploads_by_user.hit(str(ctx.user.id))
    name, table = await _table(file)
    outcome = await transfer_service.commit_import(
        db,
        ctx.workspace_id,
        project_id,
        ctx.user.id,
        table,
        _mapping(mapping, table),
        filename=name,
    )
    return ImportResultRead(created=outcome.created, suites_created=outcome.suites_created)


@router.get(
    "/export",
    response_class=Response,
    responses={200: {"content": {"application/octet-stream": {}}, "description": "The file"}},
)
async def export_cases(
    ctx: WorkspaceCtx,
    db: DbSession,
    project_id: uuid.UUID,
    format: ExportFormat = "xlsx",
    status: TestCaseStatus | None = None,
    tz: Annotated[str, Query(max_length=64)] = "UTC",
) -> Response:
    limits.exports_by_user.hit(str(ctx.user.id))
    exported = await transfer_service.export_project(
        db, ctx.workspace_id, project_id, fmt=format, status=status, tz=activity.zone(tz)
    )
    return Response(
        content=exported.content,
        media_type=EXPORT_FORMATS[format],
        headers={
            "Content-Disposition": f'attachment; filename="{exported.filename}"',
            "Cache-Control": "no-store",
        },
    )
