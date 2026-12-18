"""A small JSON Schema checker for capability arguments: objects of strings, integers,
booleans and string arrays, with required fields, enums, lengths, ranges and no unknown keys.
Enough for every capability FORGE offers, and the same schema is published to MCP clients."""

import uuid
from collections.abc import Mapping
from typing import Any

from forge_core.errors import InvalidError


def _check(name: str, value: Any, rule: Mapping[str, Any]) -> Any:
    kind = rule.get("type")
    if kind == "string":
        if not isinstance(value, str):
            raise InvalidError(f"{name} must be text.")
        value = value.strip()
        if len(value) > int(rule.get("maxLength", 10_000)):
            raise InvalidError(f"{name} is too long.")
        if len(value) < int(rule.get("minLength", 0)):
            raise InvalidError(f"{name} is required.")
        if rule.get("format") == "uuid":
            try:
                uuid.UUID(value)
            except ValueError:
                raise InvalidError(f"{name} must be an id.") from None
    elif kind == "integer":
        if isinstance(value, bool) or not isinstance(value, int):
            raise InvalidError(f"{name} must be a whole number.")
        if "minimum" in rule and value < rule["minimum"]:
            raise InvalidError(f"{name} must be at least {rule['minimum']}.")
        if "maximum" in rule and value > rule["maximum"]:
            raise InvalidError(f"{name} must be at most {rule['maximum']}.")
    elif kind == "boolean":
        if not isinstance(value, bool):
            raise InvalidError(f"{name} must be true or false.")
    elif kind == "array":
        if not isinstance(value, list) or len(value) > int(rule.get("maxItems", 50)):
            raise InvalidError(f"{name} must be a short list.")
        return [_check(f"{name}[{i}]", item, rule.get("items", {})) for i, item in enumerate(value)]
    else:  # pragma: no cover - a schema bug, caught by the registry tests
        raise TypeError(f"unsupported schema type {kind!r}")
    if "enum" in rule and value not in rule["enum"]:
        raise InvalidError(f"{name} must be one of: {', '.join(map(str, rule['enum']))}.")
    return value


def validate_args(schema: Mapping[str, Any], args: Mapping[str, Any] | None) -> dict[str, Any]:
    """Checked arguments (strings trimmed), or InvalidError naming the first problem."""
    args = dict(args or {})
    properties: Mapping[str, Mapping[str, Any]] = schema.get("properties", {})
    unknown = sorted(set(args) - set(properties))
    if unknown:
        raise InvalidError(f"Unknown argument: {unknown[0]}.")
    for required in schema.get("required", ()):
        if args.get(required) is None:
            raise InvalidError(f"{required} is required.")
    return {
        key: _check(key, value, properties[key]) for key, value in args.items() if value is not None
    }
