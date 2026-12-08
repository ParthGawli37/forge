import pytest

from alie.adapter import (
    Action,
    ActionKind,
    AdapterUnavailableError,
    InvalidLocatorError,
    StaleElementError,
    UnsupportedActionError,
    UnsupportedLocatorError,
)
from alie.kinds import ElementKind, Platform
from alie.locators import Locator, Strategy
from alie.testing import FakeAdapter, FakeScreen, contract_screen, el


def _find(adapter: FakeAdapter, text: str) -> list[str]:
    return [adapter.snapshot(h).path or "" for h in adapter.find_all(Locator.parse(text))]


@pytest.fixture
def adapter() -> FakeAdapter:
    return FakeAdapter(contract_screen())


@pytest.mark.parametrize(
    ("locator", "count"),
    [
        ("id=save", 1),
        ("name=email", 1),
        ("test_id=save-button", 1),
        ("class_name=row-delete", 2),
        ("tag_name=BUTTON", 5),
        ("text=Delete", 2),
        ("role=button|Save", 1),
        ("role=button", 5),
        ("role=text_input|Email", 1),  # accessible name from the label
        ("xpath=//button", 5),
        ("xpath=//*[@id='save']", 1),
        ('xpath=//button[text()="Reset"]', 1),
        ("xpath=//button[@data-testid='save-button']", 1),
        ("xpath=/html[1]/body[1]/form[1]/button[1]", 1),
        ("xpath=/html[1]/body[1]/form[1]/button[9]", 0),
        ("css=#save", 1),
        ("css=button.row-delete", 2),
        ('css=button[data-testid="save-button"]', 1),
        ("css=input[type=email]", 1),
        ("css=[disabled]", 0),
        ("css=*", 15),
    ],
)
def test_locator_strategies(adapter: FakeAdapter, locator: str, count: int):
    assert len(adapter.find_all(Locator.parse(locator))) == count


def test_paths_are_xpath_positions_among_same_tag_siblings(adapter: FakeAdapter):
    assert _find(adapter, "text=Reset") == ["/html[1]/body[1]/form[1]/button[2]"]
    assert _find(adapter, "class_name=row-delete") == [
        "/html[1]/body[1]/ul[1]/li[1]/button[1]",
        "/html[1]/body[1]/ul[1]/li[2]/button[1]",
    ]


@pytest.mark.parametrize(
    "locator",
    [
        "xpath=//form//button",
        "xpath=//button[@id='save' or @id='reset']",
        "css=form > button",
        "css=a, b",
    ],
)
def test_outside_the_subset_is_refused_not_guessed(adapter: FakeAdapter, locator: str):
    with pytest.raises(UnsupportedLocatorError):
        adapter.find_all(Locator.parse(locator))


@pytest.mark.parametrize("locator", ["xpath=//button[@id='x'", "css=button[type='x]"])
def test_malformed_expressions(adapter: FakeAdapter, locator: str):
    with pytest.raises(InvalidLocatorError):
        adapter.find_all(Locator.parse(locator))


def test_snapshot_context(adapter: FakeAdapter):
    (handle,) = adapter.find_all(Locator(Strategy.ID, "reset"))
    snap = adapter.snapshot(handle)
    assert [a.tag for a in snap.ancestors] == ["form", "body", "html"]
    assert snap.ancestors[0].native_id == "profile"
    # Two siblings before and up to two after.
    assert [n.text for n in snap.neighbours] == [None, "Save", "Advanced"]
    assert snap.index_in_parent == 3 and snap.depth == 3


def test_hidden_parents_hide_children():
    screen = FakeScreen.web(
        "http://alie.test/", el("body", el("div", el("button", text="Go"), visible=False))
    )
    adapter = FakeAdapter(screen)
    (handle,) = adapter.find_all(Locator(Strategy.TEXT, "Go"))
    assert adapter.state(handle).visible is False


def test_navigation_makes_old_handles_stale(adapter: FakeAdapter):
    (handle,) = adapter.find_all(Locator(Strategy.ID, "save"))
    adapter.show(contract_screen())
    with pytest.raises(StaleElementError):
        adapter.snapshot(handle)
    with pytest.raises(StaleElementError):
        adapter.perform(handle, Action(ActionKind.CLICK))


def test_action_hooks_can_navigate():
    done = FakeScreen.web("http://alie.test/done", el("body", el("h1", text="Thanks")))
    start = FakeScreen.web(
        "http://alie.test/pay",
        el("body", el("button", text="Pay", on_action=lambda a, _action: a.show(done))),
    )
    adapter = FakeAdapter(start)
    (pay,) = adapter.find_all(Locator(Strategy.TEXT, "Pay"))
    adapter.perform(pay, Action(ActionKind.CLICK))
    assert adapter.context().screen_id == "/done"
    assert adapter.actions == [("/body[1]/button[1]", Action(ActionKind.CLICK))]


def test_typing_and_unsupported_actions(adapter: FakeAdapter):
    (email,) = adapter.find_all(Locator(Strategy.NAME, "email"))
    adapter.perform(email, Action(ActionKind.TYPE_TEXT, "a@b.test"))
    assert adapter.screen.entries[email.position].node.typed == "a@b.test"
    adapter.perform(email, Action(ActionKind.CLEAR))
    assert adapter.screen.entries[email.position].node.typed == ""
    (save,) = adapter.find_all(Locator(Strategy.ID, "save"))
    with pytest.raises(UnsupportedActionError):
        adapter.perform(save, Action(ActionKind.TYPE_TEXT, "x"))
    with pytest.raises(UnsupportedActionError):
        adapter.perform(save, Action(ActionKind.SELECT_OPTION, "x"))


def test_action_text_stays_out_of_repr():
    assert "hunter2" not in repr(Action(ActionKind.TYPE_TEXT, "hunter2"))
    with pytest.raises(ValueError, match="needs text"):
        Action(ActionKind.TYPE_TEXT)
    with pytest.raises(ValueError, match="takes no text"):
        Action(ActionKind.CLICK, "x")


def test_closed_session(adapter: FakeAdapter):
    adapter.available = False
    with pytest.raises(AdapterUnavailableError):
        adapter.find_all(Locator(Strategy.ID, "save"))
    with pytest.raises(AdapterUnavailableError):
        adapter.context()


def test_inspect_can_be_switched_off():
    adapter = FakeAdapter(contract_screen(), inspect=False)
    with pytest.raises(UnsupportedActionError):
        adapter.inspect()


def test_android_screen_uses_native_vocabulary():
    screen = FakeScreen.app(
        Platform.ANDROID,
        "com.shop",
        ".CheckoutActivity",
        el(
            "android.widget.FrameLayout",
            el("android.widget.TextView", text="Total 20.00"),
            el("android.widget.Button", text="PAY", id="com.shop:id/pay", test_id="pay"),
            el("android.view.View", text="Help", clickable=True),
        ),
    )
    adapter = FakeAdapter(screen)
    assert len(adapter.find_all(Locator(Strategy.ACCESSIBILITY_ID, "pay"))) == 1
    assert len(adapter.find_all(Locator(Strategy.ID, "com.shop:id/pay"))) == 1
    assert len(adapter.find_all(Locator(Strategy.CLASS_NAME, "android.widget.Button"))) == 1
    assert len(adapter.find_all(Locator.parse("xpath=//*[@content-desc='pay']"))) == 1
    assert len(adapter.find_all(Locator.parse("xpath=//*[@resource-id='com.shop:id/pay']"))) == 1
    buttons = adapter.inspect(kinds=frozenset({ElementKind.BUTTON}))
    assert [c.snapshot.text for c in buttons] == ["PAY", "Help"]
    with pytest.raises(UnsupportedLocatorError):
        adapter.find_all(Locator(Strategy.CSS, "button"))
    with pytest.raises(UnsupportedLocatorError):
        adapter.find_all(Locator(Strategy.ANDROID_UIAUTOMATOR, "new UiSelector()"))


def test_inspect_never_exceeds_its_limit(adapter: FakeAdapter):
    assert adapter.inspect(limit=0) == []
    assert len(adapter.inspect(limit=2)) == 2


def test_long_texts_are_compared_in_full():
    long_a, long_b = "a" * 200 + "X", "a" * 200 + "Y"
    adapter = FakeAdapter(
        FakeScreen.web(
            "https://example.test/",
            el("body", el("button", text=long_a), el("button", text=long_b)),
        )
    )
    assert len(adapter.find_all(Locator(Strategy.TEXT, long_a))) == 1
    assert len(adapter.find_all(Locator(Strategy.XPATH, f"//button[text()='{long_b}']"))) == 1


def test_css_values_keep_inner_quotes():
    adapter = FakeAdapter(
        FakeScreen.web(
            "https://example.test/",
            el(
                "body",
                el("button", attributes={"title": "'Pay'"}),
                el("button", attributes={"title": "Pay"}),
            ),
        )
    )
    assert len(adapter.find_all(Locator.parse("""css=button[title="'Pay'"]"""))) == 1
    assert len(adapter.find_all(Locator.parse('css=button[title="Pay"]'))) == 1
