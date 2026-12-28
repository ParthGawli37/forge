import pytest
from alie.locators import Locator, Strategy

def test_from_dict_accepts_case_insensitive_strategy():
    data = {"strategy": "CSS", "value": "button.pay"}
    loc = Locator.from_dict(data)
    assert isinstance(loc, Locator)
    assert loc.strategy is Strategy.CSS
    assert loc.value == "button.pay"
