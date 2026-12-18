"""TESTFORGE capabilities offered to outside actors (ADR 0041): read tools over projects,
test cases, defects and project documents. Every handler works inside the caller's
workspace (the host sets it on the session, and Postgres RLS enforces it) and returns plain
JSON."""

import uuid
from collections.abc import Mapping
from datetime import datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from forge_core.capabilities import Capability
from forge_core.runtime import ToolEnv
from testforge import defect_service, document_service, service
from testforge.defect_service import label
from testforge.models import (
    Defect,
    DefectSeverity,
    DefectStatus,
    Project,
    TestCase,
    TestCaseStatus,
)

SESSION = "db_session"
OPEN_STATUSES = (
    DefectStatus.NEW,
    DefectStatus.OPEN,
    DefectStatus.IN_PROGRESS,
    DefectStatus.FIXED,
    DefectStatus.DEFERRED,
)


def _db(env: ToolEnv) -> AsyncSession:
    db = env.service(SESSION)
    if not isinstance(db, AsyncSession):
        raise TypeError("the host must provide a database session")
    return db


def _id(value: str) -> uuid.UUID:
    return uuid.UUID(value)  # validated as a uuid by the schema


def _when(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


def _obj(properties: Mapping[str, Any], required: tuple[str, ...] = ()) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": dict(properties),
        "required": list(required),
        "additionalProperties": False,
    }


_ID = {"type": "string", "format": "uuid", "maxLength": 36}
_LIMIT = {"type": "integer", "minimum": 1, "maximum": 100, "description": "Default 50"}
_OFFSET = {"type": "integer", "minimum": 0, "maximum": 100_000}


def _project(p: Project) -> dict[str, Any]:
    return {"id": str(p.id), "name": p.name, "description": p.description}


def _case_row(c: TestCase) -> dict[str, Any]:
    return {
        "id": str(c.id),
        "title": c.title,
        "status": c.status.value,
        "priority": c.priority.value,
        "suite_id": str(c.suite_id) if c.suite_id else None,
    }


def _defect_row(d: Defect) -> dict[str, Any]:
    return {
        "id": str(d.id),
        "key": label(d),
        "title": d.title,
        "status": d.status.value,
        "severity": d.severity.value,
        "priority": d.priority.value,
        "updated_at": _when(d.updated_at),
    }


async def list_projects(env: ToolEnv, args: dict[str, Any]) -> Mapping[str, Any]:
    rows, total = await service.list_projects(
        _db(env), env.workspace_id, limit=args.get("limit", 50), offset=args.get("offset", 0)
    )
    return {"projects": [_project(p) for p in rows], "total": total}


async def get_project(env: ToolEnv, args: dict[str, Any]) -> Mapping[str, Any]:
    db = _db(env)
    project = await service.get_project(db, env.workspace_id, _id(args["project_id"]))
    cases = dict.fromkeys((s.value for s in TestCaseStatus), 0)
    for status, n in await db.execute(
        select(TestCase.status, func.count())
        .where(TestCase.workspace_id == env.workspace_id, TestCase.project_id == project.id)
        .group_by(TestCase.status)
    ):
        cases[str(status)] = int(n)
    open_defects = await db.scalar(
        select(func.count()).where(
            Defect.workspace_id == env.workspace_id,
            Defect.project_id == project.id,
            Defect.status.in_(OPEN_STATUSES),
        )
    )
    return _project(project) | {"test_cases": cases, "open_defects": int(open_defects or 0)}


async def list_test_cases(env: ToolEnv, args: dict[str, Any]) -> Mapping[str, Any]:
    status = args.get("status")
    rows, total = await service.list_test_cases(
        _db(env),
        env.workspace_id,
        _id(args["project_id"]),
        status=TestCaseStatus(status) if status else None,
        suite_id=None,
        limit=args.get("limit", 50),
        offset=args.get("offset", 0),
    )
    return {"test_cases": [_case_row(c) for c in rows], "total": total}


async def get_test_case(env: ToolEnv, args: dict[str, Any]) -> Mapping[str, Any]:
    case = await service.get_test_case(_db(env), env.workspace_id, _id(args["test_case_id"]))
    return _case_row(case) | {
        "project_id": str(case.project_id),
        "preconditions": case.preconditions,
        "steps": [
            {"action": str(s.get("action", "")), "expected": str(s.get("expected", ""))}
            for s in case.steps
        ],
        "updated_at": _when(case.updated_at),
    }


async def list_defects(env: ToolEnv, args: dict[str, Any]) -> Mapping[str, Any]:
    rows, total = await defect_service.list_defects(
        _db(env),
        env.workspace_id,
        _id(args["project_id"]),
        status=[DefectStatus(s) for s in args.get("status", [])] or None,
        severity=[DefectSeverity(s) for s in args.get("severity", [])] or None,
        q=args.get("query"),
        limit=args.get("limit", 50),
        offset=args.get("offset", 0),
    )
    return {"defects": [_defect_row(d) for d in rows], "total": total}


async def get_defect(env: ToolEnv, args: dict[str, Any]) -> Mapping[str, Any]:
    detail = await defect_service.get_defect(_db(env), env.workspace_id, _id(args["defect_id"]))
    d = detail.defect
    return _defect_row(d) | {
        "project_id": str(d.project_id),
        "description": d.description,
        "steps_to_reproduce": d.steps_to_reproduce,
        "expected_result": d.expected_result,
        "actual_result": d.actual_result,
        "environment": d.environment,
        "test_case_id": str(d.test_case_id) if d.test_case_id else None,
        "duplicate_of_id": str(d.duplicate_of_id) if d.duplicate_of_id else None,
        "fixed_in": d.fixed_in,
        "verified_in": d.verified_in,
        "resolution_note": d.resolution_note,
        "reopen_count": d.reopen_count,
        "created_at": _when(d.created_at),
        "next_statuses": [s.value for s in detail.allowed],
        "attachments": [
            {"filename": a.filename, "kind": a.kind.value, "size_bytes": a.size_bytes}
            for a in detail.attachments
        ],
    }


async def list_documents(env: ToolEnv, args: dict[str, Any]) -> Mapping[str, Any]:
    rows = await document_service.list_documents(
        _db(env), env.workspace_id, _id(args["project_id"])
    )
    return {
        "documents": [
            {
                "id": str(i.document.id),
                "title": i.document.title,
                "version": i.document.current_version,
                "filename": i.current.filename,
                "format": i.current.format,
                "passages": i.current.passage_count,
                "partial": i.current.truncated,
                "updated_at": _when(i.document.updated_at),
            }
            for i in rows
        ]
    }


async def search_documents(env: ToolEnv, args: dict[str, Any]) -> Mapping[str, Any]:
    project = args.get("project_id")
    document = args.get("document_id")
    hits = await document_service.search(
        _db(env),
        env.workspace_id,
        args["query"],
        project_id=_id(project) if project else None,
        document_id=_id(document) if document else None,
        limit=args.get("limit", 8),
    )
    return {
        "results": [
            {
                "citation": h.citation,
                "document_id": str(h.document_id),
                "title": h.title,
                "version": h.version,
                "passage": h.passage,
                "location": h.locator,
                "heading": h.heading,
                "text": h.content,
                "partial": h.partial,
            }
            for h in hits
        ],
        "match": hits[0].match if hits else "none",
        "note": (
            "Quote and cite these passages; say so when they do not answer the question."
            " A result marked partial comes from a file that was only partly indexed."
        ),
    }


async def get_document(env: ToolEnv, args: dict[str, Any]) -> Mapping[str, Any]:
    doc, ver, rows = await document_service.passages(
        _db(env),
        env.workspace_id,
        _id(args["document_id"]),
        version=args.get("version"),
        offset=args.get("offset", 0),
        limit=args.get("limit", 50),
    )
    return {
        "id": str(doc.id),
        "title": doc.title,
        "version": ver.number,
        "current_version": doc.current_version,
        "filename": ver.filename,
        "total_passages": ver.passage_count,
        "partial": ver.truncated,
        "passages": [
            {
                "passage": p.ordinal,
                "location": p.locator,
                "heading": p.heading,
                "text": p.content,
                "citation": f"{doc.title} v{ver.number}, {p.locator}",
            }
            for p in rows
        ],
    }


def testforge_capabilities() -> list[Capability]:
    return [
        Capability(
            "list_projects",
            "List projects",
            "Lists the QA projects in this FORGE workspace (id, name, description), by name.",
            "read",
            list_projects,
            _obj({"limit": _LIMIT, "offset": _OFFSET}),
        ),
        Capability(
            "get_project",
            "Get a project",
            "One project with its test case counts by status and its number of open defects.",
            "read",
            get_project,
            _obj({"project_id": _ID}, ("project_id",)),
        ),
        Capability(
            "list_test_cases",
            "List test cases",
            "Test cases of a project (id, title, status, priority), by title. Use get_test_case"
            " for the steps.",
            "read",
            list_test_cases,
            _obj(
                {
                    "project_id": _ID,
                    "status": {"type": "string", "enum": [s.value for s in TestCaseStatus]},
                    "limit": _LIMIT,
                    "offset": _OFFSET,
                },
                ("project_id",),
            ),
        ),
        Capability(
            "get_test_case",
            "Get a test case",
            "One test case with its preconditions and its steps (action and expected result).",
            "read",
            get_test_case,
            _obj({"test_case_id": _ID}, ("test_case_id",)),
        ),
        Capability(
            "list_defects",
            "List defects",
            "Defects (bugs) of a project, newest first, with key (DEF-n), title, status,"
            " severity and priority. Filter by status, severity, or a query that matches the"
            " title or a DEF number.",
            "read",
            list_defects,
            _obj(
                {
                    "project_id": _ID,
                    "status": {
                        "type": "array",
                        "items": {"type": "string", "enum": [s.value for s in DefectStatus]},
                        "maxItems": 9,
                    },
                    "severity": {
                        "type": "array",
                        "items": {"type": "string", "enum": [s.value for s in DefectSeverity]},
                        "maxItems": 4,
                    },
                    "query": {"type": "string", "maxLength": 200},
                    "limit": _LIMIT,
                    "offset": _OFFSET,
                },
                ("project_id",),
            ),
        ),
        Capability(
            "get_defect",
            "Get a defect",
            "One defect in full: description, steps to reproduce, expected and actual result,"
            " environment, linked test case, fix and verification builds, the statuses it can"
            " move to next, and its attachment names.",
            "read",
            get_defect,
            _obj({"defect_id": _ID}, ("defect_id",)),
        ),
        Capability(
            "list_documents",
            "List project documents",
            "Documents uploaded to a project (requirements, specs, notes): title, current"
            " version, file name and format.",
            "read",
            list_documents,
            _obj({"project_id": _ID}, ("project_id",)),
        ),
        Capability(
            "search_documents",
            "Search project documents",
            "Keyword search over the current version of the workspace's documents. Each result"
            " is a passage with a citation (document, version, page or lines). Narrow it to a"
            " project or one document. Cite results when you use them.",
            "read",
            search_documents,
            _obj(
                {
                    "query": {"type": "string", "minLength": 1, "maxLength": 300},
                    "project_id": _ID,
                    "document_id": _ID,
                    "limit": {"type": "integer", "minimum": 1, "maximum": 20},
                },
                ("query",),
            ),
        ),
        Capability(
            "get_document",
            "Read a document",
            "The passages of a document in order, each with its place and citation. Defaults"
            " to the current version; page through long documents with offset and limit.",
            "read",
            get_document,
            _obj(
                {
                    "document_id": _ID,
                    "version": {"type": "integer", "minimum": 1, "maximum": 100},
                    "offset": _OFFSET,
                    "limit": _LIMIT,
                },
                ("document_id",),
            ),
        ),
    ]


__all__ = ["SESSION", "testforge_capabilities"]
