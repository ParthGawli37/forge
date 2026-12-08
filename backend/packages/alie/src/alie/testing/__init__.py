"""Test support shipped with ALIE: the in-memory adapter and the adapter contract suite."""

from alie.testing.contract import (
    CONTRACT_URL,
    WEB_CONTRACT_PAGE,
    AdapterContract,
    ContractPage,
    contract_screen,
)
from alie.testing.fake import FakeAdapter, FakeHandle, FakeNode, FakeScreen, el

__all__ = [
    "CONTRACT_URL",
    "WEB_CONTRACT_PAGE",
    "AdapterContract",
    "ContractPage",
    "FakeAdapter",
    "FakeHandle",
    "FakeNode",
    "FakeScreen",
    "contract_screen",
    "el",
]
