"""The Today page: watching a repository with a fake GitHub, and the checklist."""

import json
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from pydantic import SecretStr

from forge_app.connect import build_registry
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
