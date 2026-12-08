import pytest

from alie.kinds import (
    INTERACTIVE_KINDS,
    ElementKind,
    kind_from_android,
    kind_from_ios,
    kind_from_uia,
    kind_from_web,
)


@pytest.mark.parametrize(
    ("tag", "role", "input_type", "expected"),
    [
        ("button", None, None, ElementKind.BUTTON),
        ("a", None, None, ElementKind.LINK),
        ("a", "button", None, ElementKind.BUTTON),  # an explicit role wins over the tag
        ("div", "switch checkbox", None, ElementKind.SWITCH),  # first known role token wins
        ("div", "presentation", None, ElementKind.CONTAINER),  # unknown role: fall back to tag
        ("input", None, None, ElementKind.TEXT_INPUT),
        ("INPUT", None, "Submit", ElementKind.BUTTON),
        ("input", None, "checkbox", ElementKind.CHECKBOX),
        ("input", None, "email", ElementKind.TEXT_INPUT),
        ("input", None, "hidden", ElementKind.OTHER),
        ("h3", None, None, ElementKind.HEADING),
        ("custom-widget", None, None, ElementKind.OTHER),
    ],
)
def test_web_kinds(tag: str, role: str | None, input_type: str | None, expected: ElementKind):
    assert kind_from_web(tag, role, input_type) is expected


@pytest.mark.parametrize(
    ("class_name", "clickable", "expected"),
    [
        ("android.widget.Button", False, ElementKind.BUTTON),
        ("android.widget.ImageButton", False, ElementKind.BUTTON),
        ("android.widget.ToggleButton", False, ElementKind.SWITCH),
        ("androidx.appcompat.widget.SwitchCompat", False, ElementKind.SWITCH),
        ("android.widget.CheckBox", False, ElementKind.CHECKBOX),
        ("android.widget.RadioButton", False, ElementKind.RADIO),
        ("android.widget.EditText", False, ElementKind.TEXT_INPUT),
        ("android.widget.TextView", False, ElementKind.TEXT),
        ("android.widget.TextView", True, ElementKind.BUTTON),  # tappable text acts as a button
        ("android.widget.FrameLayout", False, ElementKind.CONTAINER),
        ("android.view.View", True, ElementKind.BUTTON),  # Compose reports plain Views
        ("android.view.View", False, ElementKind.OTHER),
    ],
)
def test_android_kinds(class_name: str, clickable: bool, expected: ElementKind):
    assert kind_from_android(class_name, clickable=clickable) is expected


def test_ios_and_desktop_kinds():
    assert kind_from_ios("XCUIElementTypeButton") is ElementKind.BUTTON
    assert kind_from_ios("SecureTextField") is ElementKind.TEXT_INPUT
    assert kind_from_ios("XCUIElementTypeUnknownThing") is ElementKind.OTHER
    assert kind_from_uia("ControlType.Edit") is ElementKind.TEXT_INPUT
    assert kind_from_uia("Hyperlink") is ElementKind.LINK
    assert kind_from_uia("Calendar") is ElementKind.OTHER


def test_interactive_kinds_exclude_static_content():
    assert ElementKind.BUTTON in INTERACTIVE_KINDS
    assert not {ElementKind.TEXT, ElementKind.CONTAINER, ElementKind.HEADING} & INTERACTIVE_KINDS
