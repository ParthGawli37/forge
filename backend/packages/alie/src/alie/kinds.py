"""Normalized element kinds, and the mapping from each platform's own type names.

Web pages say ``<button>`` or ``role="button"``, Android says ``android.widget.Button``, iOS
says ``XCUIElementTypeButton`` and Windows UI Automation says ``Button``. Matching compares
the *kind* (what the control is for), so a button that became ``<a role="button">`` is still a
button. Adapters call these functions; the core never sees the raw names except as ``tag``.
"""

from enum import StrEnum


class Platform(StrEnum):
    WEB = "web"
    ANDROID = "android"
    IOS = "ios"
    DESKTOP = "desktop"


class ElementKind(StrEnum):
    BUTTON = "button"
    LINK = "link"
    TEXT_INPUT = "text_input"
    CHECKBOX = "checkbox"
    RADIO = "radio"
    SWITCH = "switch"
    SELECT = "select"
    OPTION = "option"
    SLIDER = "slider"
    TAB = "tab"
    MENU_ITEM = "menu_item"
    IMAGE = "image"
    HEADING = "heading"
    TEXT = "text"
    LIST = "list"
    LIST_ITEM = "list_item"
    TABLE = "table"
    CELL = "cell"
    DIALOG = "dialog"
    FORM = "form"
    CONTAINER = "container"
    OTHER = "other"


#: Kinds a person acts on. Healing for an action only considers interactive kinds.
INTERACTIVE_KINDS = frozenset(
    {
        ElementKind.BUTTON,
        ElementKind.LINK,
        ElementKind.TEXT_INPUT,
        ElementKind.CHECKBOX,
        ElementKind.RADIO,
        ElementKind.SWITCH,
        ElementKind.SELECT,
        ElementKind.OPTION,
        ElementKind.SLIDER,
        ElementKind.TAB,
        ElementKind.MENU_ITEM,
    }
)

_WEB_ROLES: dict[str, ElementKind] = {
    "button": ElementKind.BUTTON,
    "link": ElementKind.LINK,
    "textbox": ElementKind.TEXT_INPUT,
    "searchbox": ElementKind.TEXT_INPUT,
    "combobox": ElementKind.SELECT,
    "listbox": ElementKind.SELECT,
    "checkbox": ElementKind.CHECKBOX,
    "radio": ElementKind.RADIO,
    "switch": ElementKind.SWITCH,
    "option": ElementKind.OPTION,
    "slider": ElementKind.SLIDER,
    "tab": ElementKind.TAB,
    "menuitem": ElementKind.MENU_ITEM,
    "menuitemcheckbox": ElementKind.MENU_ITEM,
    "menuitemradio": ElementKind.MENU_ITEM,
    "img": ElementKind.IMAGE,
    "image": ElementKind.IMAGE,
    "heading": ElementKind.HEADING,
    "list": ElementKind.LIST,
    "listitem": ElementKind.LIST_ITEM,
    "table": ElementKind.TABLE,
    "grid": ElementKind.TABLE,
    "cell": ElementKind.CELL,
    "gridcell": ElementKind.CELL,
    "dialog": ElementKind.DIALOG,
    "alertdialog": ElementKind.DIALOG,
    "form": ElementKind.FORM,
}

_WEB_TAGS: dict[str, ElementKind] = {
    "button": ElementKind.BUTTON,
    "a": ElementKind.LINK,
    "textarea": ElementKind.TEXT_INPUT,
    "select": ElementKind.SELECT,
    "option": ElementKind.OPTION,
    "img": ElementKind.IMAGE,
    "svg": ElementKind.IMAGE,
    "h1": ElementKind.HEADING,
    "h2": ElementKind.HEADING,
    "h3": ElementKind.HEADING,
    "h4": ElementKind.HEADING,
    "h5": ElementKind.HEADING,
    "h6": ElementKind.HEADING,
    "ul": ElementKind.LIST,
    "ol": ElementKind.LIST,
    "li": ElementKind.LIST_ITEM,
    "table": ElementKind.TABLE,
    "td": ElementKind.CELL,
    "th": ElementKind.CELL,
    "dialog": ElementKind.DIALOG,
    "form": ElementKind.FORM,
    "p": ElementKind.TEXT,
    "span": ElementKind.TEXT,
    "label": ElementKind.TEXT,
    "div": ElementKind.CONTAINER,
    "section": ElementKind.CONTAINER,
    "main": ElementKind.CONTAINER,
    "nav": ElementKind.CONTAINER,
    "header": ElementKind.CONTAINER,
    "footer": ElementKind.CONTAINER,
    "article": ElementKind.CONTAINER,
    "aside": ElementKind.CONTAINER,
    "fieldset": ElementKind.CONTAINER,
    "body": ElementKind.CONTAINER,
    "html": ElementKind.CONTAINER,
}

_WEB_INPUT_TYPES: dict[str, ElementKind] = {
    "button": ElementKind.BUTTON,
    "submit": ElementKind.BUTTON,
    "reset": ElementKind.BUTTON,
    "image": ElementKind.BUTTON,
    "checkbox": ElementKind.CHECKBOX,
    "radio": ElementKind.RADIO,
    "range": ElementKind.SLIDER,
    "hidden": ElementKind.OTHER,
}


def kind_from_web(tag: str, role: str | None = None, input_type: str | None = None) -> ElementKind:
    """Kind of an HTML element. An explicit ARIA role wins over the tag, as in browsers."""
    if role:
        # The first recognised token wins: role="switch checkbox" means a switch.
        for token in role.lower().split():
            if token in _WEB_ROLES:
                return _WEB_ROLES[token]
    tag = tag.lower()
    if tag == "input":
        return _WEB_INPUT_TYPES.get((input_type or "text").lower(), ElementKind.TEXT_INPUT)
    return _WEB_TAGS.get(tag, ElementKind.OTHER)


_ANDROID_SUFFIXES: tuple[tuple[str, ElementKind], ...] = (
    # Order matters: "CompoundButton" and "ImageButton" must hit their own rule before "Button".
    ("Switch", ElementKind.SWITCH),
    ("SwitchCompat", ElementKind.SWITCH),
    ("SwitchMaterial", ElementKind.SWITCH),
    ("ToggleButton", ElementKind.SWITCH),
    ("CheckBox", ElementKind.CHECKBOX),
    ("RadioButton", ElementKind.RADIO),
    ("ImageButton", ElementKind.BUTTON),
    ("Button", ElementKind.BUTTON),
    ("EditText", ElementKind.TEXT_INPUT),
    ("AutoCompleteTextView", ElementKind.TEXT_INPUT),
    ("Spinner", ElementKind.SELECT),
    ("SeekBar", ElementKind.SLIDER),
    ("ImageView", ElementKind.IMAGE),
    ("TextView", ElementKind.TEXT),
    ("RecyclerView", ElementKind.LIST),
    ("ListView", ElementKind.LIST),
    ("Layout", ElementKind.CONTAINER),
    ("ViewGroup", ElementKind.CONTAINER),
    ("ScrollView", ElementKind.CONTAINER),
)


def kind_from_android(class_name: str, *, clickable: bool = False) -> ElementKind:
    """Kind of an Android view from its class (``android.widget.Button``) or Compose node.

    A clickable plain ``View``, ``TextView`` or layout is treated as a button: Compose and many
    custom views report a generic class for things a person taps.
    """
    simple = class_name.rsplit(".", 1)[-1]
    for suffix, kind in _ANDROID_SUFFIXES:
        if simple.endswith(suffix):
            if clickable and kind in {ElementKind.TEXT, ElementKind.CONTAINER}:
                return ElementKind.BUTTON
            return kind
    return ElementKind.BUTTON if clickable else ElementKind.OTHER


_IOS_TYPES: dict[str, ElementKind] = {
    "Button": ElementKind.BUTTON,
    "Link": ElementKind.LINK,
    "TextField": ElementKind.TEXT_INPUT,
    "SecureTextField": ElementKind.TEXT_INPUT,
    "SearchField": ElementKind.TEXT_INPUT,
    "TextView": ElementKind.TEXT_INPUT,
    "Switch": ElementKind.SWITCH,
    "Toggle": ElementKind.SWITCH,
    "Slider": ElementKind.SLIDER,
    "Picker": ElementKind.SELECT,
    "PickerWheel": ElementKind.SELECT,
    "SegmentedControl": ElementKind.TAB,
    "Tab": ElementKind.TAB,
    "MenuItem": ElementKind.MENU_ITEM,
    "Image": ElementKind.IMAGE,
    "StaticText": ElementKind.TEXT,
    "Table": ElementKind.LIST,
    "CollectionView": ElementKind.LIST,
    "Cell": ElementKind.LIST_ITEM,
    "Alert": ElementKind.DIALOG,
    "Sheet": ElementKind.DIALOG,
    "Other": ElementKind.CONTAINER,
    "Window": ElementKind.CONTAINER,
    "ScrollView": ElementKind.CONTAINER,
}


def kind_from_ios(element_type: str) -> ElementKind:
    """Kind of an XCUITest element from ``XCUIElementTypeButton`` (or ``Button``)."""
    return _IOS_TYPES.get(element_type.removeprefix("XCUIElementType"), ElementKind.OTHER)


_UIA_TYPES: dict[str, ElementKind] = {
    "Button": ElementKind.BUTTON,
    "SplitButton": ElementKind.BUTTON,
    "Hyperlink": ElementKind.LINK,
    "Edit": ElementKind.TEXT_INPUT,
    "Document": ElementKind.TEXT_INPUT,
    "CheckBox": ElementKind.CHECKBOX,
    "RadioButton": ElementKind.RADIO,
    "ComboBox": ElementKind.SELECT,
    "List": ElementKind.LIST,
    "ListItem": ElementKind.LIST_ITEM,
    "Slider": ElementKind.SLIDER,
    "TabItem": ElementKind.TAB,
    "MenuItem": ElementKind.MENU_ITEM,
    "Image": ElementKind.IMAGE,
    "Text": ElementKind.TEXT,
    "Header": ElementKind.HEADING,
    "Table": ElementKind.TABLE,
    "DataGrid": ElementKind.TABLE,
    "DataItem": ElementKind.CELL,
    "Window": ElementKind.CONTAINER,
    "Pane": ElementKind.CONTAINER,
    "Group": ElementKind.CONTAINER,
}


def kind_from_uia(control_type: str) -> ElementKind:
    """Kind of a Windows UI Automation element from ``ControlType.Button`` (or ``Button``)."""
    return _UIA_TYPES.get(control_type.removeprefix("ControlType."), ElementKind.OTHER)
