"""Checklist lines become tasks in a pretend ClickUp, and "done" stays the same on both sides."""

import json
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from pydantic import SecretStr

from forge_app.monitor.clickup import list_number
from forge_core.errors import InvalidError
from tests.integration.helpers import Actor, register_actor

pytestmark = [pytest.mark.anyio, pytest.mark.integration]

TOKEN = "pk_1_TEST"
LINK = "https://app.clickup.com/90123/v/li/901200"
OPEN = {"status": "to do", "orderindex": 0, "type": "open"}
DONE = {"status": "complete", "orderindex": 2, "type": "closed"}


def millis(when: datetime) -> int:
    return int(when.timestamp() * 1000)


class FakeClickUp:
    def __init__(self) -> None:
        self.calls: list[httpx.Request] = []
        self.tasks: dict[str, dict[str, Any]] = {}
        self.fail: dict[str, int] = {}  # method -> status code
        self.lose_answer = False

    def names(self) -> list[str]:
        return [t["name"] for t in self.tasks.values()]

    def set(self, task_id: str, status: dict[str, Any]) -> None:
        self.tasks[task_id] |= {"status": status, "date_updated": millis(datetime.now(UTC))}

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.calls.append(request)
        path = request.url.path.removeprefix("/api/v2")
        if code := self.fail.get(request.method):
            return httpx.Response(code, json={"err": "nope"})
        if path == "/user":
            return httpx.Response(200, json={"user": {"id": 7}})
        if path == "/list/901200" or path == "/list/901300":
            return httpx.Response(200, json={"name": "Work", "statuses": [DONE, OPEN]})
        if request.method == "GET" and path.endswith("/task"):
            params = request.url.params
            assert params["include_closed"] == "true"
            since = int(params.get("date_updated_gt") or params["date_created_gt"])
            rows = [t for t in self.tasks.values() if t["date_updated"] > since]
            return httpx.Response(200, json={"tasks": rows, "last_page": True})
        if request.method == "POST":
            number = f"t{len(self.tasks) + 1}"
            self.tasks[number] = {
                **json.loads(request.content),
                "id": number,
                "url": f"https://app.clickup.com/t/{number}",
                "status": OPEN,
                "date_updated": millis(datetime.now(UTC)),
            }
            if self.lose_answer:
                raise httpx.ReadTimeout("lost")
            return httpx.Response(200, json=self.tasks[number])
        if request.method == "PUT":
            number = path.rpartition("/")[2]
            if number not in self.tasks:
                return httpx.Response(404, json={})
            status = json.loads(request.content)["status"]
            self.set(number, DONE if status == "complete" else OPEN)
            return httpx.Response(200, json=self.tasks[number])
        return httpx.Response(404, json={})


@pytest.fixture
def clickup(app: FastAPI) -> FakeClickUp:
    fake = FakeClickUp()
    app.state.settings = app.state.settings.model_copy(
        update={"local_mode": True, "clickup_token": SecretStr(TOKEN)}
    )
    app.state.clickup.transport = httpx.MockTransport(fake)
    return fake


class Page:
    """Ada's Today page."""

    def __init__(self, app: FastAPI, ada: Actor) -> None:
        self.app, self.http = app, ada.client
        self.base = f"/api/v1/w/{ada.workspace_id}/monitor"

    async def connect(self, link: str = LINK, *, with_text: bool = True) -> httpx.Response:
        body = {"link": link, "with_text": with_text}
        return await self.http.put(f"{self.base}/task-list", json=body)

    async def add(self, title: str, due: datetime | None = None) -> str:
        body = {"title": title, "due_at": due.isoformat() if due else None}
        return str((await self.http.post(f"{self.base}/checklist", json=body)).json()["id"])

    async def tick(self, line: str, done: bool) -> None:
        await self.http.patch(f"{self.base}/checklist/{line}", json={"done": done})

    async def sync(self) -> None:
        assert (await self.http.post(f"{self.base}/task-list/sync")).status_code == 204
        assert await self.app.state.clickup.run_once() == 1

    async def read(self) -> dict[str, Any]:
        now = datetime.now(UTC)
        params = {"since": str(now - timedelta(days=1)), "until": str(now + timedelta(days=1))}
        response = await self.http.get(self.base, params=params)
        assert response.status_code == 200, response.text
        body: dict[str, Any] = response.json()
        return body

    async def done(self) -> dict[str, bool]:
        return {c["title"]: c["done_at"] is not None for c in (await self.read())["checklist"]}


@pytest.fixture
async def page(app: FastAPI, clickup: FakeClickUp) -> Page:
    return Page(app, await register_actor(app, "Ada"))


async def test_lines_become_tasks_once(page: Page, clickup: FakeClickUp) -> None:
    due = datetime(2027, 1, 2, 12, 30, tzinfo=UTC)
    await page.add("Write the report", due)
    finished = await page.add("Already finished")
    await page.tick(finished, True)
    connected = await page.connect()
    assert connected.status_code == 200 and connected.json()["name"] == "Work"
    assert {c.method for c in clickup.calls} == {"GET"}  # looking a list up sends nothing

    await page.sync()
    await page.sync()
    assert clickup.names() == ["Write the report"]
    task = clickup.tasks["t1"]
    assert (task["due_date"], task["due_date_time"], task["assignees"]) == (millis(due), True, [7])
    read = await page.read()
    assert read["clickup"] == "ready" and read["task_list"]["last_error"] is None
    assert read["checklist"][0]["task_url"] == "https://app.clickup.com/t/t1"
    assert TOKEN not in json.dumps(read)
    assert {c.url.host for c in clickup.calls} == {"api.clickup.com"}
    assert all(c.headers["authorization"] == TOKEN for c in clickup.calls)


async def test_chat_requests_become_tasks(page: Page, clickup: FakeClickUp) -> None:
    async def send(name: str, text: str) -> None:
        when = datetime.now(UTC).strftime("%d/%m/%y, %H:%M")
        response = await page.http.post(
            f"{page.base}/chats",
            files={"file": ("x.txt", f"{when} - Asha: {text}\nsecond line".encode())},
            data={"name": name, "me": "Parth", "timezone": "UTC"},
        )
        assert response.status_code == 200, response.text

    await page.connect()
    await send("QA Group", "@Parth please retest login by 6 pm tomorrow")
    await page.sync()
    task = clickup.tasks["t1"]
    assert task["name"] == "@Parth please retest login by 6 pm tomorrow" and task["due_date"]
    assert task["description"].startswith("WhatsApp: QA Group, from Asha\n\n@Parth please")
    assert "second line" in task["description"]

    await page.connect(with_text=False)
    await send("Dev Group", "@Parth please keep this secret")
    await page.sync()
    assert clickup.tasks["t2"]["name"] == "WhatsApp message in Dev Group"
    assert "secret" not in json.dumps(clickup.tasks["t2"])


async def test_done_is_the_same_on_both_sides(page: Page, clickup: FakeClickUp) -> None:
    first, second = await page.add("One"), await page.add("Two")
    await page.connect()
    await page.sync()
    ids = {t["name"]: number for number, t in clickup.tasks.items()}

    await page.tick(first, True)
    clickup.set(ids["Two"], DONE)
    await page.sync()
    assert clickup.tasks[ids["One"]]["status"] == DONE
    assert await page.done() == {"One": True, "Two": True}

    await page.tick(second, False)
    clickup.set(ids["One"], OPEN)
    await page.sync()
    assert clickup.tasks[ids["Two"]]["status"] == OPEN
    assert await page.done() == {"One": False, "Two": False}

    # A task deleted in ClickUp is not made again.
    del clickup.tasks[ids["One"]]
    await page.tick(first, True)
    await page.sync()
    await page.tick(first, False)
    await page.sync()
    assert clickup.names() == ["Two"]


async def test_a_lost_answer_makes_no_second_task(page: Page, clickup: FakeClickUp) -> None:
    await page.add("One")
    await page.connect()
    clickup.lose_answer = True
    await page.sync()
    assert (await page.read())["task_list"]["last_error"] == "FORGE could not reach ClickUp."
    clickup.lose_answer = False
    await page.sync()
    assert clickup.names() == ["One"]
    read = await page.read()
    assert read["task_list"]["last_error"] is None and read["checklist"][0]["task_url"]


async def test_errors_are_shown_and_retried(page: Page, clickup: FakeClickUp) -> None:
    line = await page.add("One")
    await page.connect()
    for code, words in ((401, "refused"), (429, "limit"), (500, "500"), (400, "400")):
        clickup.fail = {"POST": code}
        await page.sync()
        assert words in (await page.read())["task_list"]["last_error"]
    clickup.fail = {}
    await page.sync()
    assert clickup.names() == ["One"]

    # A task ClickUp won't update doesn't hold back the others.
    clickup.fail = {"PUT": 400}
    await page.tick(line, True)
    await page.add("Two")
    await page.sync()
    assert clickup.names() == ["One", "Two"]
    assert "1 tasks could not" in (await page.read())["task_list"]["last_error"]


async def test_connecting_and_disconnecting(app: FastAPI, page: Page, clickup: FakeClickUp) -> None:
    assert (await page.connect("https://evil.example/v/li/901200")).status_code == 422
    missing = await page.connect("999999")
    assert missing.status_code == 422 and "can't find that list" in missing.text
    assert (await page.read())["task_list"] is None

    await page.add("One")
    await page.connect()
    await page.sync()
    assert (await page.http.delete(f"{page.base}/task-list")).status_code == 204
    await page.add("Two")
    assert await app.state.clickup.run_once() == 0
    assert clickup.names() == ["One"]
    await page.connect()  # the same list again: only what is new
    await page.sync()
    assert clickup.names() == ["One", "Two"]

    ready = app.state.settings
    for update, state in (
        ({"local_mode": False}, "needs_local_mode"),
        ({"clickup_token": None}, "needs_token"),
        ({"clickup_token": SecretStr("Bearer x")}, "bad_token"),
    ):
        app.state.settings = ready.model_copy(update=update)
        assert (await page.read())["clickup"] == state
        assert (await page.connect()).status_code == 422
        assert await app.state.clickup.run_once() == 0


def test_list_links() -> None:
    for link in (
        "901200",
        " https://app.clickup.com/90123/v/li/901200 ",
        "https://app.clickup.com/90123/v/li/901200?pr=1",
        "https://app.clickup.com/90123/v/l/6-901200-1",
        "https://app.clickup.com/90123/v/l/abc-1/6-901200-1",
    ):
        assert list_number(link) == "901200", link
    for link in ("https://app.clickup.com/t/86abc", "x/li/901200", "", "../user"):
        with pytest.raises(InvalidError):
            list_number(link)
