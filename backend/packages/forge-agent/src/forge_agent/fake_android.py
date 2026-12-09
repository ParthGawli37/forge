"""A fake Android app for tests: a sign-in screen, a list that scrolls, a spinner and a
checkbox row. It implements ``AndroidSession`` and returns hierarchies with the same shape and
attributes as UiAutomator2's page source, so the driver and the Appium client are tested
without a device."""

from __future__ import annotations

from dataclasses import dataclass, field
from xml.sax.saxutils import quoteattr

from forge_agent.android import KEYS
from forge_agent.uia import Node, parse_source

WIDTH, HEIGHT, ROW = 1080, 2340, 120
PASSWORD = "s3cret!"  # noqa: S105 - the fake app's own test password


@dataclass
class E:
    """An element of the fake screen. Rows stack top to bottom, ``ROW`` pixels each."""

    cls: str
    attrs: dict[str, str] = field(default_factory=dict)
    children: list[E] = field(default_factory=list)


def _render(element: E, top: list[int], depth: int) -> str:
    start = top[0]
    inner = "".join(_render(c, top, depth + 1) for c in element.children)
    if not element.children:
        top[0] += ROW
    bottom = max(top[0], start + ROW)
    attrs = {
        "class": element.cls,
        "package": "com.demo",
        "text": "",
        "content-desc": "",
        "resource-id": "",
        "checkable": "false",
        "checked": "false",
        "clickable": "false",
        "enabled": "true",
        "password": "false",
        "scrollable": "false",
        "displayed": "true",
        "bounds": f"[0,{start}][{WIDTH},{bottom}]",
        **element.attrs,
    }
    body = " ".join(f"{k}={quoteattr(v)}" for k, v in attrs.items())
    return f"<{element.cls} {body}>{inner}</{element.cls}>"


def render(children: list[E]) -> str:
    root = E("android.widget.FrameLayout", {"bounds": f"[0,0][{WIDTH},{HEIGHT}]"}, children)
    body = _render(root, [0], 0)
    return f"<?xml version='1.0' encoding='UTF-8'?><hierarchy rotation='0'>{body}</hierarchy>"


def text(t: str, **attrs: str) -> E:
    return E("android.widget.TextView", {"text": t, **attrs})


def button(t: str, **attrs: str) -> E:
    return E("android.widget.Button", {"text": t, "clickable": "true", **attrs})


class FakeApp:
    """Implements ``AndroidSession`` with a tiny app."""

    def __init__(self) -> None:
        self.screen_name = "login"
        self.values: dict[str, str] = {"email": "", "password": ""}
        self.remember = False
        self.city = "Pune"
        self.spinner_open = False
        self.scroll = 0
        self.keys: list[int] = []
        self.launched: list[tuple[str, str | None]] = []
        self.links: list[str] = []
        self.clicks: list[str] = []
        self.closed = False
        self.move_next_rect = 0  # the next n rect() calls report a moved element
        self.crashes: list[str] = []
        self.echo_password = False
        self.focused = ""  # xpath of the field with focus
        self.literal_null_text = False
        self.swap_on_attribute = ""  # rename this text when the driver checks identity
        self.digits = ""  # shown one character per box, like an OTP screen

    # -- what the screen looks like
    def elements(self) -> list[E]:
        if self.screen_name == "login":
            remember = E(
                "android.widget.LinearLayout",
                {"clickable": "true", "resource-id": "com.demo:id/remember_row"},
                [
                    E(
                        "android.widget.CheckBox",
                        {
                            "checkable": "true",
                            "checked": str(self.remember).lower(),
                            "resource-id": "com.demo:id/remember",
                        },
                    ),
                    text("Remember me"),
                ],
            )
            items = [
                text("Welcome back"),
                text("Email"),
                E(
                    "android.widget.EditText",
                    {
                        "resource-id": "com.demo:id/email",
                        "text": self.values["email"],
                        "clickable": "true",
                    },
                ),
                E(
                    "android.widget.EditText",
                    {
                        "resource-id": "com.demo:id/password",
                        "hint": "Password",
                        "password": "true",
                        "text": "•" * len(self.values["password"]),
                        "clickable": "true",
                    },
                ),
                remember,
                E(
                    "android.widget.Spinner",
                    {"resource-id": "com.demo:id/city", "clickable": "true"},
                    [text(self.city)],
                ),
                button("Sign in", **{"resource-id": "com.demo:id/sign_in"}),
                button("Sign in with Google"),
                E("android.widget.ImageButton", {"content-desc": "Help", "clickable": "true"}),
                button("Delete account", enabled="false"),
            ]
            if self.echo_password:
                items.append(text(f"Debug: {self.values['password']}"))
            items.extend(text(d) for d in self.digits)
            if self.spinner_open:
                items = [
                    E(
                        "android.widget.ListView",
                        {},
                        [button(c) for c in ("Pune", "Mumbai", "Nagpur")],
                    )
                ]
            return items
        rows = [text(f"Bill {i}", clickable="true") for i in range(self.scroll, self.scroll + 8)]
        return [
            text(f"Hello, {self.values['email'].split('@')[0]}"),
            E(
                "androidx.recyclerview.widget.RecyclerView",
                {"scrollable": "true", "resource-id": "com.demo:id/bills"},
                rows,
            ),
        ]

    # -- AndroidSession
    def source(self) -> str:
        return render(self.elements())

    def _node(self, element: str) -> Node:
        for node in parse_source(self.source()).nodes:
            if node.xpath == element:
                return node
        raise AssertionError(f"no element {element}")

    def find_xpath(self, xpath: str) -> list[str]:
        return [n.xpath for n in parse_source(self.source()).nodes if n.xpath == xpath]

    def rect(self, element: str) -> tuple[int, int, int, int]:
        left, top, right, bottom = self._node(element).bounds
        if self.move_next_rect:
            self.move_next_rect -= 1
            top += 40
        return left, top, right - left, bottom - top

    def attribute(self, element: str, name: str) -> str | None:
        node = self._node(element)
        if self.swap_on_attribute and node.text == self.swap_on_attribute:
            return node.text + " (replaced)"  # a list refresh put another item here
        if self.literal_null_text and name == "text" and not node.text:
            return "null"  # an element whose text really changed to the word "null"
        values = {
            "class": node.cls,
            "resource-id": node.resource_id,
            # like UiAutomator2, a missing label comes back as the string "null"
            "content-desc": node.desc or "null",
            "text": node.text,
            "focused": str(element == self.focused).lower(),
        }
        return values.get(name)

    def click(self, element: str) -> None:
        node = self._node(element)
        if node.editable:
            self.focused = element
        self.clicks.append(node.label())
        if self.spinner_open:
            self.city, self.spinner_open = node.text, False
        elif node.id_name == "remember" or node.id_name == "remember_row":
            self.remember = not self.remember
        elif node.id_name == "city":
            self.spinner_open = True
        elif node.id_name == "sign_in" and self.values["password"] == PASSWORD:
            self.screen_name = "home"

    def clear(self, element: str) -> None:
        self.values[self._node(element).id_name] = ""

    def type_text(self, element: str, value: str) -> None:
        self.values[self._node(element).id_name] += value

    def press_key(self, keycode: int) -> None:
        self.keys.append(keycode)
        if keycode == KEYS["back"]:
            self.screen_name = "login"

    def swipe(self, direction: str, area: tuple[int, int, int, int]) -> None:
        if area[3] <= area[1]:
            raise ValueError("a swipe needs an area")
        if direction == "up":
            self.scroll = min(self.scroll + 4, 22)  # 30 bills, 8 on screen
        elif direction == "down":
            self.scroll = max(self.scroll - 4, 0)

    def launch(self, package: str, activity: str | None) -> None:
        self.launched.append((package, activity))

    def deep_link(self, url: str) -> None:
        self.links.append(url)

    def screenshot_png(self) -> bytes:
        return b"\x89PNG\r\n\x1a\n" + self.screen_name.encode()

    def current_app(self) -> str:
        return f"com.demo/.{self.screen_name.capitalize()}Activity"

    def crash_log(self) -> list[str]:
        return self.crashes

    def close(self) -> None:
        self.closed = True
