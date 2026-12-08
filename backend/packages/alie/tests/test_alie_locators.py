import pytest

from alie.kinds import ElementKind, Platform
from alie.locators import Locator, LocatorFormatError, Strategy


def test_parse_and_str_round_trip():
    locator = Locator.parse("css=button[data-x='a=b']")
    assert locator == Locator(Strategy.CSS, "button[data-x='a=b']")  # "=" inside the value is kept
    assert Locator.parse(str(locator)) == locator
    assert Locator.parse(" XPATH=//a").strategy is Strategy.XPATH


@pytest.mark.parametrize("text", ["button.pay", "nonsense=x", "=x", "css="])
def test_parse_refuses_bad_text(text: str):
    with pytest.raises(LocatorFormatError):
        Locator.parse(text)


def test_values_are_required_and_bounded():
    with pytest.raises(LocatorFormatError):
        Locator(Strategy.ID, "   ")
    with pytest.raises(LocatorFormatError):
        Locator(Strategy.XPATH, "/a" * 1001)


def test_role_locators():
    locator = Locator.role(ElementKind.BUTTON, "Pay now")
    assert str(locator) == "role=button|Pay now"
    assert locator.role_parts == (ElementKind.BUTTON, "Pay now")
    assert Locator(Strategy.ROLE, "link").role_parts == (ElementKind.LINK, None)
    with pytest.raises(LocatorFormatError):
        Locator(Strategy.ROLE, "spaceship|Go")
    with pytest.raises(LocatorFormatError):
        _ = Locator(Strategy.ID, "x").role_parts


def test_platform_support():
    assert Locator(Strategy.CSS, "a").supported_on(Platform.WEB)
    assert not Locator(Strategy.CSS, "a").supported_on(Platform.ANDROID)
    assert Locator(Strategy.ANDROID_UIAUTOMATOR, "new UiSelector()").supported_on(Platform.ANDROID)
    assert not Locator(Strategy.ANDROID_UIAUTOMATOR, "x").supported_on(Platform.IOS)
    assert Locator(Strategy.ACCESSIBILITY_ID, "pay").supported_on(Platform.DESKTOP)
    assert not Locator(Strategy.ACCESSIBILITY_ID, "pay").supported_on(Platform.WEB)
    for platform in Platform:
        assert Locator(Strategy.XPATH, "//x").supported_on(platform)


def test_dict_round_trip_and_refusals():
    locator = Locator(Strategy.TEST_ID, "pay")
    assert Locator.from_dict(locator.to_dict()) == locator
    with pytest.raises(LocatorFormatError):
        Locator.from_dict({"strategy": "telepathy", "value": "x"})
    with pytest.raises(LocatorFormatError):
        Locator.from_dict({"strategy": "id"})
