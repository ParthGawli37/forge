"""New messages from the owner's phone, sealed the way the Android app seals them. All made up."""

import base64
import json
import os
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from fastapi import FastAPI
from pydantic import SecretStr

from tests.integration.backups import KEY, Msgstore, contacts, seal
from tests.integration.helpers import Actor, register_actor
from tests.integration.test_monitor import send, stamp, today, zipped

pytestmark = [pytest.mark.anyio, pytest.mark.integration]

NOW = datetime.now(UTC).replace(second=20, microsecond=0) - timedelta(minutes=5)


class FakePhone:
    """What the app does with the scanned code."""

    def __init__(self, client: httpx.AsyncClient, code: str) -> None:
        kind, version, details = code.split(":")
        assert (kind, version) == ("forge-phone", "1")
        found = json.loads(base64.urlsafe_b64decode(details))
        self.client = client
        self.workspace, self.id = found["w"], found["p"]
        self.key = base64.urlsafe_b64decode(found["k"])
        self.addresses = found["a"]
        self.counter = 0

    def bound(self, direction: str) -> bytes:
        return f"forge-phone-1|{direction}|{self.workspace}|{self.id}".encode()

    def seal(self, messages: list[dict[str, Any]], **over: Any) -> bytes:
        self.counter += 1
        body = {"counter": self.counter, "zone": "UTC", "messages": messages, **over}
        nonce = os.urandom(12)
        return nonce + AESGCM(self.key).encrypt(nonce, json.dumps(body).encode(), self.bound("in"))

    async def post(self, body: bytes, phone: str | None = None) -> httpx.Response:
        url = f"/api/v1/phone/{self.workspace}/{phone or self.id}"
        return await self.client.post(url, content=body)

    def read(self, sent: bytes, got: bytes) -> dict[str, Any]:
        bound = self.bound("out") + b"|" + sent[:12]
        answer: dict[str, Any] = json.loads(AESGCM(self.key).decrypt(got[:12], got[12:], bound))
        return answer

    async def deliver(self, messages: list[dict[str, Any]], **over: Any) -> dict[str, Any]:
        body = self.seal(messages, **over)
        response = await self.post(body)
        assert response.status_code == 200, response.text
        return self.read(body, response.content)

    async def upload(self, kind: str, data: bytes, stamp: str = "1", **over: Any) -> dict[str, Any]:
        """Send a file the way the app does: ask what is there, then go on from it."""
        self.counter += 1
        answer = await self.part(kind, data[:0], stamp, len(data), 0, over)
        while answer["ok"] and (at := answer["have"]) < len(data):
            answer = await self.part(kind, data[at : at + 20_000], stamp, len(data), at, over)
        return answer

    async def part(
        self, kind: str, data: bytes, stamp: str, size: int, offset: int, over: dict[str, Any]
    ) -> dict[str, Any]:
        self.counter += 1
        head = {"counter": self.counter, "kind": kind, "stamp": stamp, "size": size}
        head |= {"offset": offset, **over}
        nonce = os.urandom(12)
        plain = json.dumps(head).encode() + b"\n" + data
        body = nonce + AESGCM(self.key).encrypt(nonce, plain, self.bound("in"))
        response = await self.client.post(
            f"/api/v1/phone/{self.workspace}/{self.id}/part", content=body
        )
        assert response.status_code == 200, response.text
        return self.read(body, response.content)


def message(text: str, minutes: float = 0, **over: Any) -> dict[str, Any]:
    at = int((NOW + timedelta(minutes=minutes)).timestamp() * 1000)
    return {"chat": "QA Group", "group": True, "author": "Asha", "text": text, "at": at, **over}


@pytest.fixture
def ready(app: FastAPI, tmp_path: Path) -> None:
    app.state.settings = app.state.settings.model_copy(
        update={
            "local_mode": True,
            "files_dir": tmp_path,
            "agent_link_secret": SecretStr("test-secret"),
            "whatsapp_backup_key": SecretStr(KEY),
            "phone_addresses": "MY-PC.local:8090, 192.168.1.5:8090, http://bad/",
        }
    )


async def connect(app: FastAPI, actor: Actor, me: str = "Parth Gavli") -> FakePhone:
    made = await actor.client.post(
        f"/api/v1/w/{actor.workspace_id}/monitor/phones", json={"me": me}
    )
    assert made.status_code == 201, made.text
    assert made.headers["cache-control"] == "no-store"
    assert made.json()["qr"].startswith("data:image/svg+xml")
    # The phone has no session cookie.
    client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://pc.local")
    return FakePhone(client, made.json()["code"])


async def test_messages_arrive_once(app: FastAPI, ready: None) -> None:
    ada = await register_actor(app, "Ada")
    phone = await connect(app, ada)
    assert phone.addresses == ["MY-PC.local:8090", "192.168.1.5:8090"]
    messages = [
        message("Total is wrong on the invoice page", -3),
        message("@Parth keep this in tracking list", -2),
        message("Lunch!", -1, chat="Ravi", group=False, author="Ravi"),
    ]
    assert await phone.deliver(messages) == {
        "ok": True,
        "needed": 1,
        "problems": [],
        "files": [],
    }
    assert (await phone.deliver(messages))["needed"] == 0
    page = await today(ada)
    assert sorted(s["name"] for s in page["sources"]) == ["QA Group", "Ravi"]
    [line] = page["checklist"]
    assert line["title"] == "@Parth keep this in tracking list"
    assert "from Asha: Total is wrong" in line["item"]["body"]
    assert page["total_items"] == 1  # the rest is not stored
    assert page["phones"][0]["seen_at"]


async def test_old_messages_only_explain_the_new_ones(app: FastAPI, ready: None) -> None:
    ada = await register_actor(app, "Ada")
    phone = await connect(app, ada)
    file = message("\U0001f4c4 plan.pdf (2 pages)", -4)
    first = [file, message("Waiting for the OTP", -3), message("4821", -2.5, author="Ravi")]
    assert (await phone.deliver(first))["needed"] == 0
    again = [{**m, "old": True} for m in [message("@Parth please check it", -20), *first]]
    # Counted: the request, and the document sent shortly before it.
    assert (await phone.deliver([*again, message("@Parth keep this", -2)]))["needed"] == 2
    page = await today(ada)
    assert "4821" not in json.dumps(page)
    [line] = page["checklist"]
    assert "from Ravi: [hidden]" in line["item"]["body"]
    assert sorted(i["title"] for i in page["items"]) == ["@Parth keep this", "plan.pdf"]


async def test_an_export_adds_only_what_the_phone_missed(app: FastAPI, ready: None) -> None:
    ada = await register_actor(app, "Ada")
    phone = await connect(app, ada)
    long = "@Parth please check " + "all of this " * 200
    await phone.deliver(
        [
            message(long[:1024], -9),
            message("ok", -8),
            message("ok", -7.9, nth=2, author="+91 98765 43210"),
            message("\U0001f4f7 Photo", -7),
            message("\U0001f4c4 plan.pdf (2 pages)", -6),
            message("\U0001f4f7 See this", -5),
        ]
    )
    page = await today(ada)
    assert "Cut short by Android" in page["checklist"][0]["item"]["body"]

    def line(minutes: float, text: str) -> str:
        return f"{stamp(NOW + timedelta(minutes=minutes))} - Asha: {text}"

    chat = "\n".join(
        [
            line(-9, long.strip()),
            line(-8, "ok"),
            line(-7.9, "ok"),
            line(-7, "<Media omitted>"),
            line(-6, "plan.pdf (file attached)"),
            line(-5, "<Media omitted>\nSee this"),
            line(-4, "The phone was off"),
        ]
    )
    done = (await send(ada, zipped(chat, {"plan.pdf": b"%PDF"}))).json()
    assert (done["read"], done["asked"], done["files"]) == (1, 0, 1)
    page = await today(ada)
    assert len(page["checklist"]) == 1
    [plan] = [i for i in page["items"] if i["title"] == "plan.pdf"]
    assert plan["file"]["name"] == "plan.pdf"


async def test_only_the_paired_phone_is_heard(app: FastAPI, ready: None) -> None:
    ada = await register_actor(app, "Ada")
    eve = await register_actor(app, "Eve")
    phone = await connect(app, ada)
    other = await connect(app, eve)
    body = phone.seal([message("@Parth please check this")])

    changed = body[:-1] + bytes([body[-1] ^ 1])
    for wrong in (b"", b"x" * 40, changed):
        assert (await phone.post(wrong)).status_code == 404
    assert (await phone.post(body, phone=str(uuid.uuid4()))).status_code == 404
    assert (await phone.post(body, phone=other.id)).status_code == 404
    other.workspace = phone.workspace  # Eve's key with Ada's workspace
    assert (await other.post(other.seal([message("Hello")]))).status_code == 404
    assert (await today(ada))["total_items"] == 0

    first = await phone.post(body)
    assert phone.read(body, first.content)["needed"] == 1
    # Somebody sends the same bytes again, or answers with an older answer.
    again = await phone.post(body)
    assert phone.read(body, again.content) == {"ok": False, "reason": "old", "counter": 1}
    with pytest.raises(InvalidTag):
        phone.read(phone.seal([]), first.content)


async def test_unreadable_and_disconnected(app: FastAPI, ready: None) -> None:
    ada = await register_actor(app, "Ada")
    phone = await connect(app, ada)
    cases: tuple[dict[str, Any], ...] = (
        {"zone": "Mars/Base"},
        {"messages": [{"chat": "x"}]},
        {"counter": 0},
    )
    for over in cases:
        assert (await phone.deliver(over.pop("messages", []), **over))["reason"] == "unreadable"
    url = f"/api/v1/w/{ada.workspace_id}/monitor/phones/{phone.id}"
    assert (await ada.client.delete(url)).status_code == 204
    assert (await ada.client.delete(url)).status_code == 404
    assert await phone.deliver([message("Hello")]) == {"ok": False, "reason": "disconnected"}
    assert (await today(ada))["sources"] == []


@pytest.mark.parametrize(
    ("changed", "state"),
    [
        ({"local_mode": False}, "needs_local_mode"),
        ({"phone_addresses": ""}, "needs_setup"),
        ({"agent_link_secret": None}, "needs_setup"),
    ],
)
async def test_phones_need_local_mode_and_setup(
    app: FastAPI, ready: None, changed: dict[str, Any], state: str
) -> None:
    ada = await register_actor(app, "Ada")
    phone = await connect(app, ada)
    app.state.settings = app.state.settings.model_copy(update=changed)
    assert (await today(ada))["phone"] == state
    url = f"/api/v1/w/{ada.workspace_id}/monitor/phones"
    assert (await ada.client.post(url, json={"me": "Ada"})).status_code == 422
    if "phone_addresses" not in changed:
        assert (await phone.post(phone.seal([]))).status_code == 404


def at(minutes: float) -> datetime:
    return NOW + timedelta(minutes=minutes)


async def test_the_backup_fills_the_gaps(app: FastAPI, ready: None, tmp_path: Path) -> None:
    ada = await register_actor(app, "Ada")
    phone = await connect(app, ada, me="Parth Gavli, +91 90000 00001")
    long = "@Parth G please check " + "all of this " * 200 + "END"
    await phone.deliver(
        [
            message(long[:1024], -30),
            message("@Parth G this is done, check it", -25),  # stored with another name
            message("@Parth pls chek the menu", -20),  # edited afterwards
            message("Nothing for anyone", -15),
            message("padding " * 128 + "@Pa", -14),  # what it asks was cut off
        ]
    )
    assert len((await today(ada))["checklist"]) == 3

    store = Msgstore(tmp_path / "msgstore.db")
    asha = store.person("919000000002", lid="777000111222")
    ravi = store.person("919000000003")
    store.person("919000000001", lid="555000111222")
    group = store.group("QA  Group")
    raw = long.replace("@Parth G", "@555000111222")
    store.message(group, asha, at(-30), raw.strip())
    store.message(group, asha, at(-25), "@555000111222 this is done, check it")
    store.message(group, asha, at(-20), "@Parth please check the menu", edited=True)
    store.message(group, asha, at(-15), "Nothing for anyone")
    store.message(group, asha, at(-14), "padding " * 128 + "@Parth please check the footer")
    store.message(group, asha, at(-12), None, kind=7)
    store.message(group, asha, at(-11), "@555000111222 please test the login today")
    folder = "Media/WhatsApp Documents"
    path = f"{folder}/DOC-1.pdf"
    store.message(group, asha, at(-10), None, kind=9, path=path, name="plan.pdf")
    store.message(group, None, at(-9), "@919000000002 I will check")
    chat = store.personal(ravi)
    store.message(chat, ravi, at(-8), "Please send me the report")
    secret = store.group("Family")
    store.message(secret, asha, at(-7), "@Parth please check the family secret")

    names = contacts(tmp_path / "wa.db", [("919000000002", "Asha"), ("919000000003", "Ravi")])
    picked = {"zone": "UTC", "chats": ["QA Group", "Ravi", "Muted Group"]}
    assert (await phone.upload("contacts", seal(names)))["ok"]
    assert (await phone.upload("backup", seal(store.bytes()), **picked))["ok"]
    await app.state.phone_uploads.wait()

    page = await today(ada)
    assert page["phones"][0]["backup_note"] == "Not found in the backup: Muted Group."
    assert sorted(s["name"] for s in page["sources"]) == ["QA Group", "Ravi"]
    assert "secret" not in json.dumps(page)
    titles = sorted(line["title"][:45] for line in page["checklist"])
    assert titles == [
        "@Parth G please check all of this all of this",
        "@Parth G this is done, check it",
        "@Parth Gavli please test the login today",
        "@Parth pls chek the menu",
        "Please send me the report",
        "padding padding padding padding padding paddi",
    ]
    [whole] = [i for i in page["items"] if i["title"].startswith("@Parth G please")]
    assert whole["body"].endswith("END")
    assert "Cut short" not in json.dumps(page)

    # The phone is asked for the document that came with a request, and sends it.
    nonce = await phone.deliver([])
    [wanted] = nonce["files"]
    assert (wanted["name"], wanted["path"]) == ("plan.pdf", path)
    assert (await phone.upload("file", b"%PDF" + bytes(50_000), wanted["key"]))["ok"]
    [plan] = [i for i in (await today(ada))["items"] if i["title"] == "plan.pdf"]
    assert plan["file"]["name"] == "plan.pdf"
    assert (await phone.deliver([]))["files"] == []

    # The next night brings the same again, and nothing is added.
    before = page["total_items"]
    await phone.upload("backup", seal(store.bytes()), "2", **picked)
    await app.state.phone_uploads.wait()
    page = await today(ada)
    assert (page["total_items"], len(page["checklist"])) == (before, 6)
    # Without the contacts nobody is called Ravi.
    assert "Ravi, Muted Group" in page["phones"][0]["backup_note"]
    folder_used = app.state.phone_uploads._folder
    assert list(folder_used.iterdir()) == []


async def test_a_file_goes_on_where_it_stopped(app: FastAPI, ready: None, tmp_path: Path) -> None:
    ada = await register_actor(app, "Ada")
    phone = await connect(app, ada)
    data = seal(Msgstore(tmp_path / "msgstore.db").bytes())
    size = len(data)
    assert (await phone.part("backup", data[:50], "1", size, 0, {}))["have"] == 50
    assert (await phone.part("backup", data[:50], "1", size, 0, {}))["have"] == 50  # sent twice
    assert (await phone.part("backup", b"", "2", size, 0, {}))["have"] == 0  # a newer backup
    assert (await phone.part("backup", data + b"x", "2", size, 0, {}))["have"] == 0
    assert (await phone.upload("backup", data, "2"))["have"] == size
    await app.state.phone_uploads.wait()
    assert (await today(ada))["phones"][0]["backup_note"].startswith("The backup of your contacts")


async def test_says_why_a_backup_was_not_read(app: FastAPI, ready: None, tmp_path: Path) -> None:
    ada = await register_actor(app, "Ada")
    phone = await connect(app, ada)
    data = seal(Msgstore(tmp_path / "msgstore.db").bytes(), "f" * 64)
    await phone.upload("backup", data)
    await app.state.phone_uploads.wait()
    assert "doesn't open this backup" in (await today(ada))["phones"][0]["backup_note"]

    for kind, reason in (("file", "not_wanted"), ("other", "unreadable")):
        assert (await phone.upload(kind, b"x"))["reason"] == reason
    assert (await phone.part("backup", b"", "3", 7 * 1024**3, 0, {}))["reason"] == "not_wanted"
    app.state.settings = app.state.settings.model_copy(update={"whatsapp_backup_key": None})
    assert (await phone.upload("backup", data, "3"))["reason"] == "no_key"
