"""Project documents (ADR 0042): upload a file, keep every version as it was uploaded, split
its text into passages that say where they came from, and search them with citations.

Search is Postgres full-text search over the current version of each document: every topic
word must match first; if nothing does, any word may (the hit is marked inexact). Each hit
cites the document, version and place ("Login spec v2, page 3, lines 4-18").
"""

import asyncio
import hashlib
import re
import uuid
from dataclasses import dataclass
from pathlib import PurePosixPath, PureWindowsPath

from sqlalchemy import delete, func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from forge_core import activity
from forge_core.errors import ConflictError, ForbiddenError, InvalidError, NotFoundError
from testforge.documents import extract
from testforge.models import Document, DocumentPassage, DocumentVersion
from testforge.service import get_project

SUBJECT = "document"
MAX_DOCUMENTS_PER_PROJECT = 500
MAX_VERSIONS = 100
# Original files kept per workspace, so one workspace cannot fill a shared database.
MAX_WORKSPACE_BYTES = 1024 * 1024 * 1024
MAX_RESULTS = 20
MAX_TITLE = 200
MAX_QUERY = 300
_WORD = re.compile(r"\w[\w'-]*")


@dataclass(frozen=True, slots=True)
class DocumentSummary:
    document: Document
    current: DocumentVersion


@dataclass(frozen=True, slots=True)
class DocumentDetail:
    document: Document
    versions: list[DocumentVersion]  # newest first


@dataclass(frozen=True, slots=True)
class SearchHit:
    document_id: uuid.UUID
    project_id: uuid.UUID
    title: str
    version: int
    passage: int
    locator: str
    heading: str
    content: str
    snippet: str  # with [[highlights]]
    rank: float
    match: str  # all | any
    partial: bool = False  # the file was only partly indexed (past the reading limits)

    @property
    def citation(self) -> str:
        return f"{self.title} v{self.version}, {self.locator}"


def _no_nul(*texts: str) -> None:
    # Postgres text cannot hold NUL: refuse it here with a readable error instead of a 500.
    if any("\x00" in t for t in texts):
        raise InvalidError("The file name, title and note can't contain NUL characters.")


def title_from(filename: str) -> str:
    name = PureWindowsPath(PurePosixPath(filename).name).name
    stem = name.rsplit(".", 1)[0] if "." in name else name
    return " ".join(stem.replace("_", " ").split())[:MAX_TITLE] or "Untitled document"


def _clean_title(title: str) -> str:
    title = " ".join(title.split())
    if not title:
        raise InvalidError("A document needs a title.")
    if len(title) > MAX_TITLE:
        raise InvalidError(f"A title can be at most {MAX_TITLE} characters.")
    return title


async def _document(db: AsyncSession, workspace_id: uuid.UUID, document_id: uuid.UUID) -> Document:
    doc = await db.scalar(
        select(Document).where(Document.workspace_id == workspace_id, Document.id == document_id)
    )
    if doc is None:
        raise NotFoundError("Document not found.")
    return doc


async def _version(
    db: AsyncSession, workspace_id: uuid.UUID, document_id: uuid.UUID, number: int
) -> DocumentVersion:
    version = await db.scalar(
        select(DocumentVersion).where(
            DocumentVersion.workspace_id == workspace_id,
            DocumentVersion.document_id == document_id,
            DocumentVersion.number == number,
        )
    )
    if version is None:
        raise NotFoundError("That version of the document doesn't exist.")
    return version


async def _read(filename: str, data: bytes) -> tuple[extract.Extracted, list[extract.Passage]]:
    def work() -> tuple[extract.Extracted, list[extract.Passage]]:
        doc = extract.extract(filename, data)
        return doc, extract.passages(doc)

    try:
        doc, parts = await asyncio.to_thread(work)
    except extract.ExtractError as exc:
        raise InvalidError(str(exc)) from None
    if not parts:
        raise InvalidError("FORGE found no text in that file (a scanned PDF needs OCR first).")
    return doc, parts


async def _store_version(
    db: AsyncSession,
    doc: Document,
    number: int,
    *,
    filename: str,
    data: bytes,
    note: str,
    user_id: uuid.UUID | None,
    actor_id: uuid.UUID | None,
) -> DocumentVersion:
    # Read the file before taking the workspace lock: slow parsing never holds other uploads.
    extracted, parts = await _read(filename, data)
    # One upload at a time per workspace past this point, so two cannot both fit the budget.
    await db.execute(
        text("SELECT pg_advisory_xact_lock(hashtext('tf_documents_quota'), hashtext(:ws))"),
        {"ws": str(doc.workspace_id)},
    )
    stored = await db.scalar(
        select(func.coalesce(func.sum(DocumentVersion.size_bytes), 0)).where(
            DocumentVersion.workspace_id == doc.workspace_id
        )
    )
    if int(stored or 0) + len(data) > MAX_WORKSPACE_BYTES:
        raise InvalidError(
            "This workspace already keeps 1 GB of document files. Delete old documents first."
        )
    version = DocumentVersion(
        workspace_id=doc.workspace_id,
        document_id=doc.id,
        number=number,
        filename=filename[:200] or "document",
        format=extracted.format,
        size_bytes=len(data),
        sha256=hashlib.sha256(data).hexdigest(),
        char_count=extracted.char_count,
        passage_count=len(parts),
        truncated=extracted.truncated,
        note=note.strip()[:300],
        data=data,
        uploaded_by=user_id,
        uploaded_by_actor=actor_id,
    )
    db.add(version)
    await db.flush()
    db.add_all(
        DocumentPassage(
            workspace_id=doc.workspace_id,
            version_id=version.id,
            document_id=doc.id,
            version_number=number,
            ordinal=p.ordinal,
            locator=p.locator[:120],
            heading=p.heading,
            content=p.text,
        )
        for p in parts
    )
    return version


async def create_document(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    project_id: uuid.UUID,
    user_id: uuid.UUID,
    *,
    filename: str,
    data: bytes,
    title: str = "",
    note: str = "",
    actor_id: uuid.UUID | None = None,
) -> DocumentSummary:
    _no_nul(filename, title, note)
    await get_project(db, workspace_id, project_id)
    title = _clean_title(title or title_from(filename))
    # One create at a time per project, so two cannot both take the last free place.
    await db.execute(
        text("SELECT pg_advisory_xact_lock(hashtext('tf_documents_project'), hashtext(:p))"),
        {"p": str(project_id)},
    )
    count = await db.scalar(
        select(func.count()).where(
            Document.workspace_id == workspace_id, Document.project_id == project_id
        )
    )
    if (count or 0) >= MAX_DOCUMENTS_PER_PROJECT:
        raise InvalidError(f"A project can hold at most {MAX_DOCUMENTS_PER_PROJECT} documents.")
    doc = Document(
        workspace_id=workspace_id,
        project_id=project_id,
        title=title,
        current_version=1,
        created_by=user_id,
    )
    db.add(doc)
    try:
        await db.flush()
    except IntegrityError:
        await db.rollback()
        raise ConflictError(
            "This project already has a document with that title. Upload a new version of it "
            "instead, or pick another title."
        ) from None
    version = await _store_version(
        db, doc, 1, filename=filename, data=data, note=note, user_id=user_id, actor_id=actor_id
    )
    await activity.record(
        db,
        workspace_id=workspace_id,
        user_id=user_id,
        kind="document.added",
        title=f"Added document {title}",
        subject_type=SUBJECT,
        subject_id=doc.id,
        scope_id=project_id,
        details={"version": 1, "format": version.format},
    )
    await db.commit()
    await db.refresh(doc)
    return DocumentSummary(doc, version)


async def add_version(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    document_id: uuid.UUID,
    user_id: uuid.UUID,
    *,
    filename: str,
    data: bytes,
    note: str = "",
    actor_id: uuid.UUID | None = None,
) -> DocumentSummary:
    _no_nul(filename, note)
    doc = await db.scalar(
        select(Document)
        .where(Document.workspace_id == workspace_id, Document.id == document_id)
        .with_for_update()
    )
    if doc is None:
        raise NotFoundError("Document not found.")
    current = await _version(db, workspace_id, doc.id, doc.current_version)
    if current.sha256 == hashlib.sha256(data).hexdigest():
        raise ConflictError("That file is the same as the current version.")
    if doc.current_version >= MAX_VERSIONS:
        raise InvalidError(f"A document can keep at most {MAX_VERSIONS} versions.")
    number = doc.current_version + 1
    version = await _store_version(
        db, doc, number, filename=filename, data=data, note=note, user_id=user_id, actor_id=actor_id
    )
    doc.current_version = number
    await activity.record(
        db,
        workspace_id=workspace_id,
        user_id=user_id,
        kind="document.versioned",
        title=f"Uploaded version {number} of {doc.title}",
        subject_type=SUBJECT,
        subject_id=doc.id,
        scope_id=doc.project_id,
        details={"version": number, "format": version.format},
    )
    await db.commit()
    await db.refresh(doc)
    return DocumentSummary(doc, version)


async def list_documents(
    db: AsyncSession, workspace_id: uuid.UUID, project_id: uuid.UUID
) -> list[DocumentSummary]:
    await get_project(db, workspace_id, project_id)
    rows = await db.execute(
        select(Document, DocumentVersion)
        .join(
            DocumentVersion,
            (DocumentVersion.workspace_id == Document.workspace_id)
            & (DocumentVersion.document_id == Document.id)
            & (DocumentVersion.number == Document.current_version),
        )
        .where(Document.workspace_id == workspace_id, Document.project_id == project_id)
        .order_by(Document.updated_at.desc(), Document.title)
    )
    return [DocumentSummary(d, v) for d, v in rows.all()]


async def get_document(
    db: AsyncSession, workspace_id: uuid.UUID, document_id: uuid.UUID
) -> DocumentDetail:
    doc = await _document(db, workspace_id, document_id)
    versions = await db.scalars(
        select(DocumentVersion)
        .where(DocumentVersion.workspace_id == workspace_id, DocumentVersion.document_id == doc.id)
        .order_by(DocumentVersion.number.desc())
    )
    return DocumentDetail(doc, list(versions))


async def passages(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    document_id: uuid.UUID,
    *,
    version: int | None = None,
    offset: int = 0,
    limit: int = 50,
) -> tuple[Document, DocumentVersion, list[DocumentPassage]]:
    doc = await _document(db, workspace_id, document_id)
    ver = await _version(db, workspace_id, doc.id, version or doc.current_version)
    rows = await db.scalars(
        select(DocumentPassage)
        .where(DocumentPassage.workspace_id == workspace_id, DocumentPassage.version_id == ver.id)
        .order_by(DocumentPassage.ordinal)
        .offset(max(offset, 0))
        .limit(max(1, min(limit, 200)))
    )
    items = list(rows)
    if not items and offset < ver.passage_count:  # the version was deleted mid-read
        raise NotFoundError("That version of the document doesn't exist.")
    return doc, ver, items


async def read_file(
    db: AsyncSession, workspace_id: uuid.UUID, document_id: uuid.UUID, number: int
) -> tuple[DocumentVersion, bytes]:
    ver = await _version(db, workspace_id, document_id, number)
    data = await db.scalar(select(DocumentVersion.data).where(DocumentVersion.id == ver.id))
    if data is None:  # deleted between the two reads
        raise NotFoundError("That version of the document doesn't exist.")
    return ver, data


async def rename_document(
    db: AsyncSession, workspace_id: uuid.UUID, document_id: uuid.UUID, title: str
) -> Document:
    _no_nul(title)
    doc = await _document(db, workspace_id, document_id)
    doc.title = _clean_title(title)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise ConflictError("This project already has a document with that title.") from None
    await db.refresh(doc)
    return doc


async def delete_document(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    document_id: uuid.UUID,
    user_id: uuid.UUID,
    *,
    is_owner: bool,
) -> None:
    """Only the person who added it or a workspace owner may delete a document."""
    doc = await _document(db, workspace_id, document_id)
    if not is_owner and doc.created_by != user_id:
        raise ForbiddenError("Only the person who added it or a workspace owner can delete it.")
    await db.execute(
        delete(Document).where(Document.workspace_id == workspace_id, Document.id == doc.id)
    )
    await db.commit()


_SEARCH = text(
    """
    WITH q AS (
        SELECT CASE WHEN :mode = 'all' THEN plainto_tsquery('english', :terms)
               ELSE to_tsquery('english', :terms) END AS query
    )
    SELECT d.id AS document_id, d.project_id, d.title, p.version_number, p.ordinal, p.locator,
           p.heading, p.content, v.truncated,
           ts_rank_cd(p.search, q.query) AS rank,
           ts_headline('english', p.content, q.query,
               'StartSel=[[, StopSel=]], MaxWords=35, MinWords=12, MaxFragments=2') AS snippet
    FROM tf_document_passages p
    JOIN tf_documents d
      ON d.workspace_id = p.workspace_id AND d.id = p.document_id
     AND p.version_number = d.current_version
    JOIN tf_document_versions v
      ON v.workspace_id = d.workspace_id AND v.document_id = d.id
     AND v.number = d.current_version
    CROSS JOIN q
    WHERE p.workspace_id = :ws AND p.search @@ q.query
      AND (CAST(:project AS uuid) IS NULL OR d.project_id = CAST(:project AS uuid))
      AND (CAST(:document AS uuid) IS NULL OR d.id = CAST(:document AS uuid))
    ORDER BY rank DESC, d.title, p.ordinal
    LIMIT :limit
    """
)


async def search(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    query: str,
    *,
    project_id: uuid.UUID | None = None,
    document_id: uuid.UUID | None = None,
    limit: int = 10,
) -> list[SearchHit]:
    if project_id is not None:
        await get_project(db, workspace_id, project_id)
    if document_id is not None:
        await _document(db, workspace_id, document_id)
    # Postgres's English parser drops stopwords; every other word is a keyword here.
    words = sorted(set(_WORD.findall(query.lower()[:MAX_QUERY])))
    if not words:
        return []
    terms = " ".join(words)
    limit = max(1, min(limit, MAX_RESULTS))
    attempts = [("all", terms)]
    if len(words) > 1:
        # Joined words count as their parts here ("log-in" and "log_in" match "log" or "in").
        parts = sorted({p for w in words for p in re.split(r"[-_']", w) if p})
        attempts.append(("any", " | ".join("'" + p.replace("'", "''") + "'" for p in parts)))
    for mode, value in attempts:
        rows = await db.execute(
            _SEARCH,
            {
                "mode": mode,
                "terms": value,
                "ws": workspace_id,
                "project": project_id,
                "document": document_id,
                "limit": limit,
            },
        )
        hits = [
            SearchHit(
                r.document_id,
                r.project_id,
                r.title,
                r.version_number,
                r.ordinal,
                r.locator,
                r.heading,
                r.content,
                r.snippet,
                float(r.rank),
                mode,
                bool(r.truncated),
            )
            for r in rows
        ]
        if hits:
            return hits
    return []
