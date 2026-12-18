"""Capabilities: the one list of things an outside actor (an LLM client or an agent) may do in
FORGE (ADR 0041). The REST external API and the MCP server both serve this list, so a
capability is written once and offered everywhere.

Each capability has an ``effect`` (the same scale as runtime tools) and the policy turns that
effect plus the actor's grant into ``allow``, ``ask`` or ``deny``:

- ``read`` defaults to allow; writes default to ask (a person approves); ``external`` to deny.
- An Owner's grant can loosen or tighten that, except that ``write_final`` never becomes
  ``allow``: hard-to-undo actions always need a person.
"""

from forge_core.capabilities.policy import DEFAULT_GRANTS, GRANTS, Grant, decide
from forge_core.capabilities.registry import (
    Capability,
    CapabilityDenied,
    CapabilityRegistry,
    Handler,
    NeedsApproval,
    invoke,
)
from forge_core.capabilities.schema import validate_args

__all__ = [
    "DEFAULT_GRANTS",
    "GRANTS",
    "Capability",
    "CapabilityDenied",
    "CapabilityRegistry",
    "Grant",
    "Handler",
    "NeedsApproval",
    "decide",
    "invoke",
    "validate_args",
]
