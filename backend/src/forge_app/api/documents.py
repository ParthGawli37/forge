"""Project documents over HTTP (ADR 0042): upload, versions, passages, download, search."""

import uuid
from datetime import datetime
from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, File, Form, Query, Response, UploadFile, status
from pydantic import BaseModel, Field

from forge_app import limits
from forge_app.platform.auth.dependencies import DbSession
from forge_app.platform.workspaces.context import WorkspaceCtx
from forge_core.errors import InvalidError
from testforge import document_service as docs
from testforge.documents import extract
from testforge.models import DocumentVersion

router = APIRouter(prefix="/w/{workspace_id}", tags=["documents"])


class VersionRead(BaseModel):
    number: int
    filename: str
    format: str
    size_bytes: int
    char_count: int
    passage_count: int
    truncated: bool
    note: str
    uploaded_by: uuid.UUID | None
    uploaded_by_actor: uuid.UUID | None
    created_at: datetime


class DocumentRead(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    title: str
    current_version: int
    created_by: uuid.UUID | None
    created_at: datetime
    updated_at: datetime
    current: VersionRead


class DocumentDetailRead(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    title: str
    current_version: int
    created_by: uuid.UUID | None
    created_at: datetime
    updated_at: datetime
    versions: list[VersionRead]


class PassageRead(BaseModel):
    ordinal: int
    locator: str
    heading: str
    content: str


class PassagePage(BaseModel):
    document_id: uuid.UUID
    title: str
    version: int
    total: int
    items: list[PassageRead]


class SearchHitRead(BaseModel):
    document_id: uuid.UUID
    project_id: uuid.UUID
    title: str
    version: int
    passage: int
    locator: str
    heading: str
    snippet: str
    content: str
    citation: str
    match: str


class DocumentRename(BaseModel):
    title: str = Field(min_length=1, max_length=docs.MAX_TITLE)


def version_read(v: DocumentVersion) -> VersionRead:
    return VersionRead(
        number=v.number,
        filename=v.filename,
        format=v.format,
        size_bytes=v.size_bytes,
        char_count=v.char_count,
        passage_count=v.passage_count,
        truncated=v.truncated,
        note=v.note,
        uploaded_by=v.uploaded_by,
        uploaded_by_actor=v.uploaded_by_actor,
        created_at=v.created_at,
    )


def _summary(item: docs.DocumentSummary) -> DocumentRead:
    d = item.document
    return DocumentRead(
        id=d.id,
        project_id=d.project_id,
        title=d.title,
        # The version this summary describes (a concurrent upload may already be newer).
        current_version=item.current.number,
        created_by=d.created_by,
        created_at=d.created_at,
        updated_at=d.updated_at,
        current=version_read(item.current),
    )


DocumentFile = Annotated[
    UploadFile, File(description="Text, Markdown, CSV, Excel, Word or PDF, up to 10 MB")
]


async def _bytes(ctx: WorkspaceCtx, file: UploadFile) -> tuple[str, bytes]:
    limits.uploads_by_user.hit(str(ctx.user.id))
    data = await file.read(extract.MAX_BYTES + 1)
    if len(data) > extract.MAX_BYTES:
        raise InvalidError("The document is larger than 10 MB.")
    if not data:
        raise InvalidError("The file is empty.")
    return _short_name(file.filename or "document"), data


def _short_name(name: str, limit: int = 200) -> str:
    """At most ``limit`` characters, keeping the extension that decides the format."""
    if len(name) <= limit:
        return name
    stem, dot, ext = name.rpartition(".")
    if not dot or len(ext) > 10:
        return name[:limit]
    return f"{stem[: limit - len(ext) - 1]}.{ext}"


@router.get("/projects/{project_id}/documents", response_model=list[DocumentRead])
async def list_documents(
    ctx: WorkspaceCtx, db: DbSession, project_id: uuid.UUID
) -> list[DocumentRead]:
    return [_summary(i) for i in await docs.list_documents(db, ctx.workspace_id, project_id)]


@router.post(
    "/projects/{project_id}/documents",
    response_model=DocumentRead,
    status_code=status.HTTP_201_CREATED,
)
async def add_document(
    ctx: WorkspaceCtx,
    db: DbSession,
    project_id: uuid.UUID,
    file: DocumentFile,
    title: Annotated[str, Form(max_length=docs.MAX_TITLE)] = "",
    note: Annotated[str, Form(max_length=300)] = "",
) -> DocumentRead:
    name, data = await _bytes(ctx, file)
    item = await docs.create_document(
        db,
        ctx.workspace_id,
        project_id,
        ctx.user.id,
        filename=name,
        data=data,
        title=title,
        note=note,
    )
    return _summary(item)


@router.get("/documents/search", response_model=list[SearchHitRead])
async def search_documents(
    ctx: WorkspaceCtx,
    db: DbSession,
    q: Annotated[str, Query(max_length=300)] = "",
    project_id: uuid.UUID | None = None,
    document_id: uuid.UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=docs.MAX_RESULTS)] = 10,
) -> list[SearchHitRead]:
    hits = await docs.search(
        db, ctx.workspace_id, q, project_id=project_id, document_id=document_id, limit=limit
    )
    return [
        SearchHitRead(
            document_id=h.document_id,
            project_id=h.project_id,
            title=h.title,
            version=h.version,
            passage=h.passage,
            locator=h.locator,
            heading=h.heading,
            snippet=h.snippet,
            content=h.content,
            citation=h.citation,
            match=h.match,
        )
        for h in hits
    ]


@router.get("/documents/{document_id}", response_model=DocumentDetailRead)
async def get_document(
    ctx: WorkspaceCtx, db: DbSession, document_id: uuid.UUID
) -> DocumentDetailRead:
    detail = await docs.get_document(db, ctx.workspace_id, document_id)
    d = detail.document
    return DocumentDetailRead(
        id=d.id,
        project_id=d.project_id,
        title=d.title,
        current_version=d.current_version,
        created_by=d.created_by,
        created_at=d.created_at,
        updated_at=d.updated_at,
        versions=[version_read(v) for v in detail.versions],
    )


@router.post(
    "/documents/{document_id}/versions",
    response_model=DocumentRead,
    status_code=status.HTTP_201_CREATED,
)
async def add_version(
    ctx: WorkspaceCtx,
    db: DbSession,
    document_id: uuid.UUID,
    file: DocumentFile,
    note: Annotated[str, Form(max_length=300)] = "",
) -> DocumentRead:
    name, data = await _bytes(ctx, file)
    item = await docs.add_version(
        db, ctx.workspace_id, document_id, ctx.user.id, filename=name, data=data, note=note
    )
    return _summary(item)


@router.patch("/documents/{document_id}", response_model=DocumentDetailRead)
async def rename_document(
    ctx: WorkspaceCtx, db: DbSession, document_id: uuid.UUID, body: DocumentRename
) -> DocumentDetailRead:
    await docs.rename_document(db, ctx.workspace_id, document_id, body.title)
    return await get_document(ctx, db, document_id)


@router.delete("/documents/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_document(ctx: WorkspaceCtx, db: DbSession, document_id: uuid.UUID) -> Response:
    await docs.delete_document(
        db, ctx.workspace_id, document_id, ctx.user.id, is_owner=ctx.is_owner
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/documents/{document_id}/passages", response_model=PassagePage)
async def list_passages(
    ctx: WorkspaceCtx,
    db: DbSession,
    document_id: uuid.UUID,
    version: Annotated[int | None, Query(ge=1)] = None,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> PassagePage:
    doc, ver, rows = await docs.passages(
        db, ctx.workspace_id, document_id, version=version, offset=offset, limit=limit
    )
    return PassagePage(
        document_id=doc.id,
        title=doc.title,
        version=ver.number,
        total=ver.passage_count,
        items=[
            PassageRead(ordinal=p.ordinal, locator=p.locator, heading=p.heading, content=p.content)
            for p in rows
        ],
    )


@router.get(
    "/documents/{document_id}/versions/{number}/file",
    response_class=Response,
    responses={200: {"content": {"application/octet-stream": {}}, "description": "The file"}},
)
async def download_version(
    ctx: WorkspaceCtx, db: DbSession, document_id: uuid.UUID, number: int
) -> Response:
    ver, data = await docs.read_file(db, ctx.workspace_id, document_id, number)
    return Response(
        content=data,
        media_type="application/octet-stream",
        headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{quote(ver.filename)}",
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "default-src 'none'; sandbox",
        },
    )
