"""The capability policy, argument checks and registry in FORGE CORE (ADR 0041)."""

import uuid
from collections.abc import Mapping
from typing import Any

import pytest

from forge_core.capabilities import (
    Capability,
    CapabilityDenied,
    CapabilityRegistry,
    NeedsApproval,
    decide,
    invoke,
    validate_args,
)
from forge_core.errors import InvalidError, NotFoundError
from forge_core.runtime import ToolEnv
from testforge import capabilities as tf

pytestmark = pytest.mark.anyio

ENV = ToolEnv(uuid.uuid4(), uuid.uuid4())


async def _echo(env: ToolEnv, args: dict[str, Any]) -> Mapping[str, Any]:
    return {"args": args}


def _cap(effect: Any = "read", **schema: Any) -> Capability:
    return Capability(
        "echo",
        "Echo",
        "Returns its arguments",
        effect,
        _echo,
        schema or {"type": "object", "properties": {}},
    )


@pytest.mark.parametrize(
    ("effect", "grant", "expected"),
    [
        ("read", None, "allow"),
        ("write_reversible", None, "ask"),
        ("write_final", None, "ask"),
        ("external", None, "deny"),
        ("read", "deny", "deny"),
        ("write_reversible", "allow", "allow"),
        ("write_final", "allow", "ask"),  # hard to undo: a person always approves
        ("external", "ask", "ask"),
    ],
)
def test_decide(effect: Any, grant: Any, expected: str) -> None:
    assert decide(effect, grant) == expected


async def test_invoke_runs_only_what_the_policy_allows() -> None:
    assert await invoke(_cap(), ENV, {}, None) == {"args": {}}
    with pytest.raises(CapabilityDenied):
        await invoke(_cap(), ENV, {}, "deny")
    with pytest.raises(NeedsApproval):
        await invoke(_cap("write_reversible"), ENV, {}, None)


SCHEMA = {
    "type": "object",
    "properties": {
        "id": {"type": "string", "format": "uuid"},
        "n": {"type": "integer", "minimum": 1, "maximum": 5},
        "kind": {"type": "string", "enum": ["a", "b"]},
        "tags": {"type": "array", "items": {"type": "string", "enum": ["x", "y"]}, "maxItems": 2},
        "flag": {"type": "boolean"},
        "q": {"type": "string", "maxLength": 5},
    },
    "required": ["id"],
}


def test_validate_args_accepts_and_trims() -> None:
    good = str(uuid.uuid4())
    assert validate_args(
        SCHEMA, {"id": f" {good} ", "n": 3, "tags": ["x"], "flag": True, "q": None}
    ) == {"id": good, "n": 3, "tags": ["x"], "flag": True}


@pytest.mark.parametrize(
    ("args", "message"),
    [
        ({}, "id is required"),
        ({"id": "nope"}, "id must be an id"),
        ({"id": str(uuid.uuid4()), "n": 9}, "n must be at most 5"),
        ({"id": str(uuid.uuid4()), "n": True}, "n must be a whole number"),
        ({"id": str(uuid.uuid4()), "kind": "c"}, "kind must be one of"),
        ({"id": str(uuid.uuid4()), "tags": ["z"]}, "tags[0] must be one of"),
        ({"id": str(uuid.uuid4()), "tags": ["x", "y", "x"]}, "tags must be a short list"),
        ({"id": str(uuid.uuid4()), "flag": "yes"}, "flag must be true or false"),
        ({"id": str(uuid.uuid4()), "q": "toolong"}, "q is too long"),
        ({"id": str(uuid.uuid4()), "drop": 1}, "Unknown argument: drop"),
    ],
)
def test_validate_args_refuses(args: dict[str, Any], message: str) -> None:
    with pytest.raises(InvalidError, match=message.replace("[", r"\[").replace("]", r"\]")):
        validate_args(SCHEMA, args)


def test_registry() -> None:
    registry = CapabilityRegistry([_cap()])
    assert registry.get("echo").title == "Echo"
    with pytest.raises(NotFoundError):
        registry.get("missing")
    with pytest.raises(ValueError, match="twice"):
        registry.register(_cap())
    with pytest.raises(ValueError, match="snake_case"):
        Capability("Bad-Name", "x", "x", "read", _echo)
    with pytest.raises(ValueError, match="unknown effect"):
        Capability("x", "x", "x", "teleport", _echo)  # type: ignore[arg-type]


def test_testforge_capabilities_are_reads_with_valid_schemas() -> None:
    caps = CapabilityRegistry(tf.testforge_capabilities()).all()
    assert [c.name for c in caps] == [
        "get_defect",
        "get_document",
        "get_project",
        "get_test_case",
        "list_defects",
        "list_documents",
        "list_projects",
        "list_test_cases",
        "search_documents",
    ]
    for c in caps:
        assert c.effect == "read"
        assert c.input_schema["type"] == "object"
        assert c.input_schema["additionalProperties"] is False
        validate_args(c.input_schema, {k: str(uuid.uuid4()) for k in c.input_schema["required"]})
