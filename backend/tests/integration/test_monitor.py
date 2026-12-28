"""The Today page: watching a repository with a fake GitHub, and the checklist."""

import io
import json
import re
import zipfile
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from pydantic import SecretStr
from sqlalchemy import select

from forge_app.connect import build_registry
from forge_app.monitor.files import ForgeFolder, runs_on_windows, safe_name
from forge_app.platform.db import set_workspace
from forge_core.monitor.models import SeenMessage, WatchFile, WatchItem
from tests.integration.helpers import Actor, register_actor

pytestmark = [pytest.mark.anyio, pytest.mark.integration]

NOW = datetime.now(UTC).replace(microsecond=0)
REPO = "acme/shop"
TOKEN = "github_pat_test"


def ago(**kw: float) -> str:
    return (NOW - timedelta(**kw)).isoformat().replace("+00:00", "Z")


def link(path: str) -> str:
    return f"https://github.com/{REPO}/{path}"


def pull(number: int, title: str, **over: Any) -> dict[str, Any]:
    row = {
        "number": number, "title": title, "body": "", "state": "open", "user": {"login": "asha"},
        "html_url": link(f"pull/{number}"), "created_at": ago(hours=2), "updated_at": ago(hours=1),
        "closed_at": None, "merged_at": None, "requested_reviewers": [], "assignees": [],
    }  # fmt: skip
    return {**row, **over}


class FakeGitHub:
    def __init__(self) -> None:
        self.calls: list[httpx.Request] = []
        self.status = 200
        self.pulls = [
            pull(214, "Fix login", requested_reviewers=[{"login": "Parth"}]),
            pull(210, "New cart", state="closed", merged_at=ago(hours=1), closed_at=ago(hours=1),
                 created_at=ago(days=20)),
        ]  # fmt: skip
        self.issues = [
            {**pull(77, "Total is wrong"), "html_url": link("issues/77"),
             "assignees": [{"login": "parth"}]},
            {**self.pulls[0], "pull_request": {}},
        ]  # fmt: skip
        self.commits = [self.commit("a1", "Fix login redirect (#214)\n\nmore", ago(minutes=50))]
        self.comments = [
            {"id": 5, "body": "@parth can you retest?", "user": {"login": "asha"},
             "html_url": link("pull/214#issuecomment-5"), "created_at": ago(minutes=30)},
            {"id": 6, "body": "mail me at x@parth.dev, @parthiv", "user": {"login": "asha"},
             "html_url": link("issues/77#issuecomment-6"), "created_at": ago(minutes=20)},
        ]  # fmt: skip
        self.reviews: dict[str, list[dict[str, Any]]] = {}

    @staticmethod
    def commit(sha: str, message: str, when: str) -> dict[str, Any]:
        author = {"name": "Asha", "date": when}
        return {"sha": sha, "html_url": link(f"commit/{sha}"), "author": {"login": "asha"},
                "commit": {"message": message, "author": author, "committer": author}}  # fmt: skip

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.calls.append(request)
        if self.status != 200:
            return httpx.Response(self.status, json={"message": "nope"})
        path = request.url.path.removeprefix(f"/repos/{REPO}")
        rows: Any = {
            "": {"full_name": REPO}, "/user": {"login": "parth"}, "/pulls": self.pulls,
            "/issues": self.issues, "/commits": self.commits, "/issues/comments": self.comments,
            "/pulls/comments": [],
        }.get(path)  # fmt: skip
        if path.endswith("/reviews"):
            rows = self.reviews.get(path.split("/")[2], [])
        assert rows is not None, path
        if isinstance(rows, list) and request.url.params.get("state") == "open":
            rows = [r for r in rows if r["state"] == "open"]
        return httpx.Response(200, content=json.dumps(rows))


@pytest.fixture
def github(app: FastAPI) -> FakeGitHub:
    fake = FakeGitHub()
    app.state.settings = app.state.settings.model_copy(
        update={"local_mode": True, "github_watch_token": SecretStr(TOKEN)}
    )
    app.state.github_poller.transport = httpx.MockTransport(fake)
    return fake


async def today(actor: Actor, days: int = 7) -> dict[str, Any]:
    params = {"since": ago(days=days), "until": ago(days=-1)}
    response = await actor.client.get(f"/api/v1/w/{actor.workspace_id}/monitor", params=params)
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


async def watch(app: FastAPI, actor: Actor) -> str:
    made = await actor.client.post(
        f"/api/v1/w/{actor.workspace_id}/monitor/sources",
        json={"repo": "https://github.com/Acme/shop.git"},
    )
    assert made.status_code == 201, made.text
    assert await app.state.github_poller.run_once() == 1
    return str(made.json()["id"])


async def check_again(app: FastAPI, actor: Actor, source: str) -> None:
    url = f"/api/v1/w/{actor.workspace_id}/monitor/sources/{source}/check"
    assert (await actor.client.post(url)).status_code == 200
    assert await app.state.github_poller.run_once() == 1


async def test_a_check_reports_activity_and_what_needs_you(
    app: FastAPI, github: FakeGitHub
) -> None:
    ada = await register_actor(app, "Ada")
    source = await watch(app, ada)

    page = await today(ada)
    assert page["github"] == "ready"
    assert (page["sources"][0]["name"], page["sources"][0]["status"]) == (REPO, "ok")
    seen = {(i["kind"], i["action"], i["topic"]) for i in page["items"]}
    assert seen == {
        ("pull", "opened", "#214"),
        ("pull", "review requested", "#214"),
        ("pull", "merged", "#210"),
        ("issue", "opened", "#77"),
        ("issue", "assigned", "#77"),
        ("commit", "pushed", "#214"),
        ("comment", "commented", "#214"),
        ("comment", "commented", "#77"),
    }
    assert {line["title"] for line in page["checklist"]} == {
        "Review PR #214: Fix login",
        "Work on issue #77: Total is wrong",
        "Reply to asha on #214",
    }
    assert page["checklist"][0]["item"]["url"].startswith("https://github.com/acme/shop/")

    # FORGE only ever reads, only from GitHub's API, with the token in the header.
    assert {c.method for c in github.calls} == {"GET"}
    assert {c.url.host for c in github.calls} == {"api.github.com"}
    assert all(c.headers["authorization"] == f"Bearer {TOKEN}" for c in github.calls)
    assert TOKEN not in json.dumps(page)

    # The next check is not due yet, and checking again adds nothing twice.
    assert await app.state.github_poller.run_once() == 0
    await check_again(app, ada, source)
    again = await today(ada)
    assert len(again["items"]) == 8 and len(again["checklist"]) == 3


async def test_catches_up_after_a_failure_and_sees_late_pushes(
    app: FastAPI, github: FakeGitHub
) -> None:
    ada = await register_actor(app, "Ada")
    source = await watch(app, ada)
    before = (await today(ada))["sources"][0]["checked_until"]

    github.status = 404
    await check_again(app, ada, source)
    failed = (await today(ada))["sources"][0]
    assert failed["status"] == "error" and "can't find that repo" in failed["last_error"]
    assert failed["checked_until"] == before

    github.status = 200
    github.commits.append(github.commit("b2", "Written last week, pushed now", ago(days=6)))
    # Asked for a review again after giving one: a new line, not the old one.
    github.reviews["214"] = [
        {"id": 9, "state": "APPROVED", "body": "", "user": {"login": "parth"},
         "html_url": link("pull/214#r9"), "submitted_at": NOW.isoformat()}
    ]  # fmt: skip
    github.pulls[0]["updated_at"] = NOW.isoformat()
    await check_again(app, ada, source)
    page = await today(ada, days=1)
    assert page["sources"][0]["status"] == "ok"
    late = next(i for i in page["items"] if i["title"].startswith("Written last week"))
    assert datetime.fromisoformat(late["occurred_at"]) > NOW - timedelta(hours=1)
    assert [line["title"] for line in page["checklist"]].count("Review PR #214: Fix login") == 2


async def test_old_work_that_still_waits_is_listed_on_the_first_check(
    app: FastAPI, github: FakeGitHub
) -> None:
    github.pulls = [
        pull(9, "Old", created_at=ago(days=60), updated_at=ago(days=50),
             requested_reviewers=[{"login": "parth"}])
    ]  # fmt: skip
    github.issues, github.comments, github.commits = [], [], []
    ada = await register_actor(app, "Ada")
    await watch(app, ada)
    page = await today(ada)
    assert page["items"] == []
    assert [line["title"] for line in page["checklist"]] == ["Review PR #9: Old"]


async def test_says_when_there_was_too_much_to_read(app: FastAPI, github: FakeGitHub) -> None:
    github.commits = [github.commit(f"c{n}", "Work", ago(hours=1)) for n in range(100)]
    ada = await register_actor(app, "Ada")
    await watch(app, ada)
    source = (await today(ada))["sources"][0]
    assert source["status"] == "partial" and "Contents" in source["last_error"]


async def test_the_token_is_only_used_in_local_mode(app: FastAPI, github: FakeGitHub) -> None:
    ada = await register_actor(app, "Ada")
    url = f"/api/v1/w/{ada.workspace_id}/monitor/sources"
    assert (await ada.client.post(url, json={"repo": REPO})).status_code == 201
    ready = app.state.settings
    for update, state in (
        ({"local_mode": False}, "needs_local_mode"),
        ({"github_watch_token": None}, "needs_token"),
        ({"github_watch_token": SecretStr("ghp_classic")}, "bad_token"),
    ):
        app.state.settings = ready.model_copy(update=update)
        assert await app.state.github_poller.run_once() == 0
        assert (await today(ada))["github"] == state
    assert github.calls == []


async def test_checklist_lines_and_removing_a_source(app: FastAPI, github: FakeGitHub) -> None:
    ada = await register_actor(app, "Ada")
    source = await watch(app, ada)
    base = f"/api/v1/w/{ada.workspace_id}/monitor"

    own = await ada.client.post(f"{base}/checklist", json={"title": "  Write   the report "})
    assert own.status_code == 201 and own.json()["title"] == "Write the report"
    line = f"{base}/checklist/{own.json()['id']}"
    ticked = (await ada.client.patch(line, json={"done": True})).json()
    assert ticked["done_at"] is not None
    assert (await today(ada))["checklist"][-1]["id"] == own.json()["id"]
    assert (await ada.client.patch(line, json={"done": False})).json()["done_at"] is None

    merged = next(i for i in (await today(ada))["items"] if i["action"] == "merged")
    body = {"title": "Retest the cart", "item_id": merged["id"]}
    assert (await ada.client.post(f"{base}/checklist", json=body)).status_code == 201
    assert (await ada.client.post(f"{base}/checklist", json=body)).status_code == 409

    twice = await ada.client.post(f"{base}/sources", json={"repo": REPO})
    assert twice.status_code == 409
    for bad in ("https://example.com/a/b", "acme", "acme/..", "acme/a b"):
        assert (await ada.client.post(f"{base}/sources", json={"repo": bad})).status_code == 422

    assert (await ada.client.delete(f"{base}/sources/{source}")).status_code == 204
    left = await today(ada)
    assert left["sources"] == [] and left["items"] == []
    assert [row["title"] for row in left["checklist"]] == ["Write the report"]
    assert (await ada.client.delete(line)).status_code == 204
    assert (await today(ada))["checklist"] == []


def test_connected_ai_clients_get_no_monitor_capability() -> None:
    names = " ".join(c.name for c in build_registry().all())
    assert not any(word in names for word in ("monitor", "watch", "checklist"))


# ---- WhatsApp exports ------------------------------------------------------------------------


def stamp(when: datetime) -> str:
    return when.strftime("%d/%m/%y, %H:%M")


def zipped(chat: str, files: dict[str, bytes]) -> bytes:
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("WhatsApp Chat with QA Group.txt", chat)
        for name, content in files.items():
            archive.writestr(name, content)
    return data.getvalue()


@pytest.fixture
def folder(app: FastAPI, tmp_path: Path) -> Path:
    app.state.settings = app.state.settings.model_copy(
        update={"local_mode": True, "files_dir": tmp_path}
    )
    return tmp_path


async def send(
    actor: Actor, content: bytes, filename: str = "WhatsApp Chat with QA Group.zip", **form: str
) -> httpx.Response:
    return await actor.client.post(
        f"/api/v1/w/{actor.workspace_id}/monitor/chats",
        files={"file": (filename, content)},
        data={"me": "Parth Gavli", "timezone": "UTC", **form},
    )


CHAT = "\n".join(
    [
        f"{stamp(NOW - timedelta(days=200))} - Asha: Parth please do this very old thing",
        f"{stamp(NOW - timedelta(days=20))} - Asha: Parth please do this older thing",
        f"{stamp(NOW - timedelta(hours=5))} - Asha: @Parth please retest PR 214 by 11:30 pm",
        f"{stamp(NOW - timedelta(hours=4, minutes=50))} - Asha: login: spec.txt (file attached)",
        "Login details",
        f"{stamp(NOW - timedelta(hours=2, minutes=9))} - Ravi: setup.exe (file attached)",
        f"{stamp(NOW - timedelta(hours=2))} - Ravi: someone please look at the cart",
        f"{stamp(NOW - timedelta(hours=1))} - Parth Gavli: ok",
    ]
)
FILES = {"login: spec.txt": b"Password needs 12 characters", "setup.exe": b"MZ"}


async def test_import_a_chat_twice(app: FastAPI, folder: Path) -> None:
    ada = await register_actor(app, "Ada")
    done = await send(ada, zipped(CHAT, FILES))
    assert done.status_code == 200, done.text
    result = done.json()
    counts = [result[k] for k in ("read", "asked", "unsure", "known", "too_old", "files")]
    assert counts == [6, 1, 1, 0, 1, 1]
    assert result["source"]["name"] == "QA Group"
    assert any("run them as programs" in note for note in result["notes"])

    page = await today(ada)
    assert [line["title"] for line in page["checklist"]] == [
        "@Parth please retest PR 214 by 11:30 pm"
    ]
    assert page["checklist"][0]["due_at"] is not None
    assert page["checklist"][0]["item"]["topic"] == "#214"
    assert [(i["title"], i["reason"]) for i in page["unsure"]] == [
        ("someone please look at the cart", "A request to the group")
    ]
    [file] = [i["file"] for i in page["items"] if i["file"]]
    assert file["path"].startswith("QA Group/") and file["path"].endswith("/login_ spec.txt")
    assert (folder / file["path"]).read_bytes() == FILES["login: spec.txt"]
    opened = await ada.client.get(f"/api/v1/w/{ada.workspace_id}/monitor/files/{file['id']}")
    assert opened.content == FILES["login: spec.txt"]
    assert opened.headers["content-disposition"].startswith("attachment")

    # Search reads messages, senders and the words inside documents.
    search = f"/api/v1/w/{ada.workspace_id}/monitor/search"
    for query, count in (("characters password", 1), ("ravi cart", 1), ("gavli", 0), ("100%", 0)):
        assert len((await ada.client.get(search, params={"q": query})).json()) == count, query

    more = f"{CHAT}\n{stamp(NOW)} - Asha: Thanks"
    again = (await send(ada, zipped(more, FILES))).json()
    assert (again["read"], again["known"], again["files"]) == (1, 6, 0)
    assert len([p for p in folder.rglob("*") if p.is_file()]) == 1

    # Deleting the chat deletes its messages, checklist lines and files.
    url = f"/api/v1/w/{ada.workspace_id}/monitor/sources/{result['source']['id']}"
    assert (await ada.client.delete(url)).status_code == 204
    left = await today(ada)
    assert left["items"] == left["checklist"] == left["unsure"] == []
    assert list(folder.iterdir()) == []


async def test_files_arrive_with_a_later_export(app: FastAPI, folder: Path) -> None:
    ada = await register_actor(app, "Ada")
    line = f"{stamp(NOW)} - Asha: "
    ask = "@Parth please check this"
    first = await send(ada, f"{line}<Media omitted>\n{ask}".encode(), "chat.txt", name="QA Group")
    assert any("Include media" in note for note in first.json()["notes"])
    # Now with files: the one it was asked with, a document sent next to it, and a photo.
    chat = "\n".join(
        [f"{line}a.pdf (file attached)\n{ask}"]
        + [f"{line}{name} (file attached)" for name in ("b.pdf", "c.jpg")]
    )
    files = dict.fromkeys(("a.pdf", "b.pdf", "c.jpg"), b"x")
    second = (await send(ada, zipped(chat, files))).json()
    assert (second["read"], second["asked"], second["files"]) == (2, 0, 2)
    names = {i["file"]["name"] for i in (await today(ada))["items"]}
    assert names == {"a.pdf", "b.pdf"}


async def test_the_rest_of_the_chat_is_not_stored(app: FastAPI, folder: Path) -> None:
    ada = await register_actor(app, "Ada")
    chat = (
        f"{stamp(NOW - timedelta(hours=2))} - Ravi: Lunch at the usual place!\n"
        f"{stamp(NOW - timedelta(hours=1))} - Ravi: menu.pdf (file attached)\n"
        f"{stamp(NOW)} - Asha: @Parth please check the cart"
    )
    sent = zipped(chat, {"menu.pdf": b"%PDF"})
    done = (await send(ada, sent)).json()
    assert (done["read"], done["asked"], done["files"]) == (3, 1, 0)
    page = await today(ada)
    assert [i["title"] for i in page["items"]] == ["@Parth please check the cart"]
    async with app.state.sessionmaker() as db:
        await set_workspace(db, ada.workspace_id)
        keys = list(await db.scalars(select(SeenMessage.key)))
    assert len(keys) == 3 and all(re.fullmatch("[0-9a-f]{64}", key) for key in keys)
    assert list(folder.iterdir()) == []
    assert (await send(ada, sent)).json()["read"] == 0


async def test_a_short_ask_carries_the_message_before_it(app: FastAPI, folder: Path) -> None:
    ada = await register_actor(app, "Ada")
    chat = (
        f"{stamp(NOW - timedelta(minutes=5))} - Ravi: Total is wrong on the invoice page\n"
        f"{stamp(NOW - timedelta(minutes=4))} - Asha: @Parth keep this in tracking list"
    )
    done = await send(ada, zipped(chat, {}), "TICKETS (1).zip", name="Tickets")
    assert done.status_code == 200, done.text
    [line] = (await today(ada))["checklist"]
    assert line["title"] == "@Parth keep this in tracking list"
    assert "from Ravi: Total is wrong on the invoice page" in line["item"]["body"]


async def test_passwords_and_codes_are_never_stored(app: FastAPI, folder: Path) -> None:
    ada = await register_actor(app, "Ada")
    login = "id- asha@example.com\npwd- Example@1234"
    chat = "\n".join(
        [
            f"{stamp(NOW - timedelta(minutes=9))} - Asha: @Parth please check with {login}",
            f"{stamp(NOW - timedelta(minutes=8))} - Asha: OTP is 482913, please verify",
            f"{stamp(NOW - timedelta(minutes=7))} - Asha: logins.txt (file attached)",
            f"{stamp(NOW - timedelta(minutes=6))} - Asha: users.csv (file attached)",
        ]
    )
    files = {"logins.txt": login.encode(), "users.csv": b"name,password\nasha,mangotree\n"}
    done = await send(ada, zipped(chat, files), "WhatsApp Chat with QA.zip")
    assert done.status_code == 200, done.text
    page = json.dumps(await today(ada))
    assert "[hidden]" in page
    async with app.state.sessionmaker() as db:
        await set_workspace(db, ada.workspace_id)
        texts = list(await db.scalars(select(WatchFile.text)))
        rows = await db.execute(select(WatchItem.title, WatchItem.body))
        stored = json.dumps([*texts, *[list(row) for row in rows]])
    for secret in ("asha@example.com", "Example@1234", "482913", "mangotree"):
        assert secret not in page
        assert secret not in stored


async def test_answers_to_unsure_items_become_a_habit(app: FastAPI, folder: Path) -> None:
    ada = await register_actor(app, "Ada")
    base = f"/api/v1/w/{ada.workspace_id}/monitor"

    def chat(count: int) -> bytes:
        ask = "Asha: someone please check"
        return "\n".join(
            f"{stamp(NOW - timedelta(minutes=60 - n))} - {ask} {n}\n"
            f"{stamp(NOW - timedelta(minutes=60 - n))} - Ravi: Release {n} is due today"
            for n in range(count)
        ).encode()

    await send(ada, chat(3), "WhatsApp Chat with QA Group.txt")
    waiting = (await today(ada))["unsure"]
    assert len(waiting) == 6
    for item in waiting:
        if item["author"] == "Asha":
            gone = await ada.client.post(f"{base}/items/{item['id']}/dismiss")
            assert gone.status_code == 204
        else:
            body = {"title": item["title"], "item_id": item["id"]}
            assert (await ada.client.post(f"{base}/checklist", json=body)).json()["due_at"]
    assert (await today(ada))["unsure"] == []

    await send(ada, chat(4), "WhatsApp Chat with QA Group.txt")
    page = await today(ada)
    assert page["unsure"] == [] and len(page["items"]) == 7
    assert [line["title"] for line in page["checklist"]].count("Release 3 is due today") == 1


async def test_refused_imports(app: FastAPI, folder: Path) -> None:
    ada = await register_actor(app, "Ada")
    chat = f"{stamp(NOW)} - Asha: hi\n{stamp(NOW)} - Someone: hi"
    for response, words in (
        (await send(ada, b"notes", "notes.txt"), "name of the chat"),
        (await send(ada, b"notes", "notes.txt", name="QA"), "Export chat"),
        (await send(ada, chat.encode(), "x.txt", name="Asha"), "Your name isn't in this chat"),
        (await send(ada, chat.encode(), "x.txt", name="QA", timezone="Mars/One"), "time zone"),
        (await send(ada, chat.encode(), "x.txt", name="QA", me=" , "), "Write your name"),
        (await send(ada, zipped(chat, {})[:-30], "x.zip", name="QA"), "Export"),
    ):
        assert response.status_code == 422 and words in response.text, response.text
    assert (await today(ada))["sources"] == []

    app.state.settings = app.state.settings.model_copy(update={"local_mode": False})
    hosted = await send(ada, chat.encode(), "x.txt", name="QA")
    assert hosted.status_code == 422 and "your own computer" in hosted.text


def test_file_names_from_chats_are_safe(tmp_path: Path) -> None:
    assert safe_name("../../a:b?.pdf") == "_.._a_b_.pdf"
    assert safe_name("CON.txt") == "_CON.txt"
    assert safe_name("invoice\u202efdp.exe") == "invoice_fdp.exe"
    assert safe_name("...") == "file"
    assert len(safe_name("x" * 300 + ".pdf")) == 100
    assert runs_on_windows("a.pdf.EXE ") and not runs_on_windows("a.apk")
    saved = ForgeFolder(tmp_path / "forge")
    first, _ = saved.save("..", "2026-12-27", "a.pdf", io.BytesIO(b"1"))
    second, _ = saved.save("..", "2026-12-27", "a.pdf", io.BytesIO(b"2"))
    assert (first, second) == ("file/2026-12-27/a.pdf", "file/2026-12-27/a (2).pdf")
    (tmp_path / "secret").write_text("x")
    assert saved.find("../secret") is None
