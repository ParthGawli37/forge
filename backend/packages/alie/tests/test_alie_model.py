import json

import pytest
from hypothesis import given
from hypothesis import strategies as st

from alie.kinds import ElementKind, Platform
from alie.model import (
    MAX_ATTRIBUTES,
    MAX_TEXT,
    SCHEMA_VERSION,
    Bounds,
    ElementSnapshot,
    ElementSummary,
    ScreenContext,
    SnapshotFormatError,
)


def _button(**overrides: object) -> ElementSnapshot:
    fields: dict[str, object] = {
        "platform": Platform.WEB,
        "kind": ElementKind.BUTTON,
        "tag": "button",
        "text": "  Pay \n now ",
        "native_id": "pay",
        "classes": ("btn primary", "btn"),
        "attributes": {"Type": "submit", "value": "4111 1111", "onclick": "go()", "style": "x"},
        "ancestors": (ElementSummary(ElementKind.FORM, "form", native_id="checkout"),),
        "bounds": Bounds(10, 20, 100, 40),
    }
    fields.update(overrides)
    return ElementSnapshot(**fields)  # type: ignore[arg-type]


def test_text_and_classes_are_normalized():
    snap = _button()
    assert snap.text == "Pay now"
    assert snap.classes == ("btn", "primary")
    assert snap.best_name == "Pay now"
    assert _button(text="   ").text is None


def test_values_styles_and_handlers_are_never_kept():
    snap = _button()
    assert dict(snap.attributes) == {"type": "submit"}
    assert "4111" not in json.dumps(snap.to_dict())


def test_sizes_are_capped():
    snap = _button(
        text="x" * 5000,
        attributes={f"data-a{i:03}": "v" for i in range(200)},
        ancestors=tuple(ElementSummary(ElementKind.CONTAINER, "div") for _ in range(50)),
    )
    assert snap.text is not None and len(snap.text) == MAX_TEXT
    assert len(snap.attributes) == MAX_ATTRIBUTES
    assert len(snap.ancestors) == 8


def test_snapshots_are_immutable_values():
    snap = _button()
    assert snap == _button()
    with pytest.raises(TypeError):
        snap.attributes["type"] = "button"  # type: ignore[index]
    with pytest.raises(TypeError):
        hash(snap)


def test_native_elements_need_no_dom_fields():
    snap = ElementSnapshot(
        platform=Platform.ANDROID,
        kind=ElementKind.BUTTON,
        tag="android.widget.Button",
        accessibility_id="pay_button",
        native_id="com.shop:id/pay",
    )
    assert snap.classes == () and snap.name is None and snap.path is None
    assert ElementSnapshot.from_dict(snap.to_dict()) == snap


def test_json_round_trip_and_schema_marker():
    snap = _button(selected=False, index_in_parent=2, depth=5, path="/html[1]/body[1]")
    data = json.loads(json.dumps(snap.to_dict()))
    assert data["schema"] == SCHEMA_VERSION
    assert "label" not in data  # absent fields are left out, not stored as null
    assert ElementSnapshot.from_dict(data) == snap


@pytest.mark.parametrize(
    "change",
    [
        {"schema": 99},
        {"platform": "smart-fridge"},
        {"kind": "spaceship"},
        {"tag": ""},
        {"visible": "yes"},
        {"classes": "btn"},
        {"attributes": {"a": 1}},
        {"index_in_parent": True},
        {"index_in_parent": -1},
        {"bounds": {"x": 0}},
        {"bounds": {"x": 0, "y": 0, "width": -1, "height": 1}},
        {"ancestors": ["form"]},
        # Falsy values of the wrong type are refused, not read as "empty".
        {"classes": False},
        {"attributes": 0},
        {"ancestors": ""},
        {"neighbours": 0},
        # Bounds must be real, finite numbers.
        {"bounds": {"x": "1", "y": 0, "width": 1, "height": 1}},
        {"bounds": {"x": True, "y": 0, "width": 1, "height": 1}},
        {"bounds": {"x": 0, "y": 0, "width": float("nan"), "height": 1}},
        {"bounds": {"x": 0, "y": 0, "width": 1, "height": float("inf")}},
    ],
)
def test_from_dict_refuses_bad_data(change: dict[str, object]):
    data = _button().to_dict() | change
    with pytest.raises(SnapshotFormatError):
        ElementSnapshot.from_dict(data)


def test_from_dict_refuses_non_objects():
    with pytest.raises(SnapshotFormatError):
        ElementSnapshot.from_dict([])  # type: ignore[arg-type]


_text = st.one_of(st.none(), st.text(max_size=300))


@given(
    text=_text,
    name=_text,
    classes=st.lists(st.text(max_size=30), max_size=30),
    attributes=st.dictionaries(st.text(max_size=20), st.text(max_size=300), max_size=60),
    visible=st.booleans(),
    selected=st.one_of(st.none(), st.booleans()),
)
def test_any_snapshot_survives_json(
    text: str | None,
    name: str | None,
    classes: list[str],
    attributes: dict[str, str],
    visible: bool,
    selected: bool | None,
):
    snap = ElementSnapshot(
        platform=Platform.WEB,
        kind=ElementKind.TEXT_INPUT,
        tag="input",
        text=text,
        name=name,
        classes=tuple(classes),
        attributes=attributes,
        visible=visible,
        selected=selected,
    )
    assert ElementSnapshot.from_dict(json.loads(json.dumps(snap.to_dict()))) == snap
    # Normalizing twice changes nothing.
    assert ElementSnapshot.from_dict(snap.to_dict()).to_dict() == snap.to_dict()


def test_bounds():
    bounds = Bounds(10, 20, 100, 40)
    assert bounds.center == (60, 40)
    assert bounds.area == 4000
    with pytest.raises(ValueError, match="negative"):
        Bounds(0, 0, -1, 1)


def test_web_context_drops_query_and_fragment():
    context = ScreenContext.for_web(
        "https://Shop.example:8443/checkout/pay?token=abc#step2", title=" Pay "
    )
    assert context.app_id == "https://shop.example:8443"
    assert context.screen_id == "/checkout/pay"
    assert context.title == "Pay"
    assert "token" not in json.dumps(context.to_dict())
    assert ScreenContext.from_dict(context.to_dict()) == context
    assert ScreenContext.for_web("https://shop.example").screen_id == "/"
    assert ScreenContext.for_web("file:///tmp/page.html").app_id == "file://"
    with pytest.raises(ValueError, match="http"):
        ScreenContext.for_web("javascript:alert(1)")


def test_native_context():
    context = ScreenContext(
        platform=Platform.ANDROID,
        app_id="com.shop",
        screen_id=".CheckoutActivity",
        app_version="4.2.0 (421)",
        viewport=Bounds(0, 0, 1080, 2400),
    )
    assert ScreenContext.from_dict(context.to_dict()) == context
    with pytest.raises(ValueError, match="required"):
        ScreenContext(platform=Platform.IOS, app_id=" ", screen_id="Home")
    with pytest.raises(SnapshotFormatError):
        ScreenContext.from_dict({"schema": 1, "platform": "ios"})


def test_truncation_boundaries_survive_json():
    # Truncation can land on a space, and long class tokens can collide once truncated.
    snap = _button(text="a" * (MAX_TEXT - 1) + " b", classes=("x" * 201, "x" * 201 + "y"))
    assert snap.text == "a" * (MAX_TEXT - 1)
    assert len(snap.classes) == 1
    assert ElementSnapshot.from_dict(json.loads(json.dumps(snap.to_dict()))) == snap


def test_ipv6_origins_stay_distinct():
    with_port = ScreenContext.for_web("http://[::1]:8080/login")
    other_host = ScreenContext.for_web("http://[::1:8080]/login")
    assert with_port.app_id == "http://[::1]:8080"
    assert with_port.app_id != other_host.app_id
