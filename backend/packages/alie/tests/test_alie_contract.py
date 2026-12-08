"""The fake adapter passes the shared contract suite, and the suite catches a broken adapter."""

from collections.abc import Sequence

import pytest

from alie.adapter import AutomationAdapter
from alie.locators import Locator
from alie.testing import (
    WEB_CONTRACT_PAGE,
    AdapterContract,
    ContractPage,
    FakeAdapter,
    FakeHandle,
    contract_screen,
)


class TestFakeAdapterContract(AdapterContract):
    @pytest.fixture
    def adapter(self) -> FakeAdapter:
        return FakeAdapter(contract_screen())

    @pytest.fixture
    def page(self) -> ContractPage:
        return WEB_CONTRACT_PAGE


class TestFakeAdapterWithScreenshotsContract(TestFakeAdapterContract):
    @pytest.fixture
    def adapter(self) -> FakeAdapter:
        return FakeAdapter(contract_screen(), screenshots=True, inspect=False)


class _SwallowsErrors(FakeAdapter):
    """A broken adapter: returns nothing instead of reporting an unsupported strategy."""

    def find_all(self, locator: Locator) -> Sequence[FakeHandle]:
        if not locator.supported_on(self.platform):
            return []
        return super().find_all(locator)


def test_the_fake_satisfies_the_protocol():
    assert isinstance(FakeAdapter(contract_screen()), AutomationAdapter)


def test_the_suite_catches_an_adapter_that_hides_errors():
    suite = AdapterContract()
    broken = _SwallowsErrors(contract_screen())
    with pytest.raises(AssertionError, match="UnsupportedLocatorError"):
        suite.test_refuses_strategies_the_platform_lacks(broken, WEB_CONTRACT_PAGE)
