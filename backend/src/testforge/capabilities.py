"""TESTFORGE capabilities offered to outside actors (ADR 0041): read tools over projects,
test cases and defects. Every handler works inside the caller's workspace (the host sets it
on the session, and Postgres RLS enforces it) and returns plain JSON."""

import uuid
from collections.abc import Mapping
from datetime import datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from forge_core.capabilities import Capability
from forge_core.runtime import ToolEnv
from testforge import defect_service, service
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
    ]


__all__ = ["SESSION", "testforge_capabilities"]
