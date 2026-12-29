"""WhatsApp alerts on the owner's PC, as ``scripts/alerts.ps1`` sends them. All made up."""

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from pydantic import SecretStr
from sqlalchemy import update

from forge_app.monitor.alerts import token
from forge_app.platform.db import set_workspace
from forge_core.monitor.chat import AlertTitle, alert_title, is_summary
from forge_core.monitor.models import ChatAlerts
from tests.integration.helpers import Actor, register_actor
from tests.integration.test_monitor import send, stamp, today, zipped

pytestmark = [pytest.mark.anyio, pytest.mark.integration]

NOW = datetime.now(UTC).replace(second=58, microsecond=0) - timedelta(minutes=20)


@pytest.fixture
def ready(app: FastAPI, tmp_path: Path) -> None:
    app.state.settings = app.state.settings.model_copy(
        update={"local_mode": True, "files_dir": tmp_path, "agent_link_secret": SecretStr("s")}
    )


class Pc:
    """What the script does: titles first, then the words of what FORGE asks for."""

    def __init__(self, app: FastAPI) -> None:
        self.app = app
        self.sent: list[dict[str, Any]] = []
        transport = httpx.ASGITransport(app=app)
        self.client = httpx.AsyncClient(transport=transport, base_url="http://localhost")

    async def post(self, body: Any, key: str | None = None) -> httpx.Response:
        head = {"Authorization": f"Bearer {key or token(self.app.state.settings)}"}
        return await self.client.post("/api/v1/alerts", json=body, headers=head)

    async def show(self, *alerts: tuple[str, str, float]) -> list[str]:
        """Returns the texts FORGE asked for."""
        all_ = [
            {
                "id": n,
                "title": title,
                "text": text,
                "at": (NOW + timedelta(minutes=minutes)).isoformat(),
            }
            for n, (title, text, minutes) in enumerate(alerts)
        ]
        first = await self.post({"alerts": [{**a, "text": None} for a in all_]})
        assert first.status_code == 200, first.text
        asked = [a for a in all_ if a["id"] in first.json()["need"]]
        if asked:
            assert (await self.post({"alerts": asked})).json() == {"on": True, "need": []}
        return [str(a["text"]) for a in asked]


def url(actor: Actor, rest: str = "") -> str:
    return f"/api/v1/w/{actor.workspace_id}/monitor/alerts{rest}"


async def set_up(actor: Actor, *picked: str) -> None:
    response = await actor.client.put(url(actor), json={"me": "Parth Gavli"})
    assert response.status_code == 200, response.text
    for name in picked:
        body = {"name": name, "picked": True}
        assert (await actor.client.put(url(actor, "/chats"), json=body)).status_code == 200


async def test_only_ticked_chats_are_read(app: FastAPI, ready: None) -> None:
    ada = await register_actor(app, "Ada")
    pc = Pc(app)
    ask = ("QA Group (2 messages): Asha", "@Parth please check the cart", 0)
    private = ("Family: Ravi", "@Parth please check the secret", 0)
    assert (await pc.post({"alerts": []})).json() == {"on": False, "need": []}
    await set_up(ada)
    assert await pc.show(ask, private, ("WhatsApp", "5 messages from 2 chats", 0)) == []
    page = await today(ada)
    assert [c["name"] for c in page["alerts"]["chats"]] == ["Family", "QA Group"]
    assert page["alerts"]["status"] == "listening"
    assert page["sources"] == []

    await set_up(ada, "QA Group")
    assert await pc.show(ask, private) == [ask[1]]
    await pc.show(ask, private)  # still on the screen after the script started again
    page = await today(ada)
    assert [line["title"] for line in page["checklist"]] == [ask[1]]
    assert page["checklist"][0]["item"]["author"] == "Asha"
    assert "secret" not in json.dumps(page)
    assert page["alerts"]["chats"][0] == {"name": "QA Group", "group": True, "picked": True}

    assert (await ada.client.delete(url(ada))).status_code == 204
    assert await pc.show(ask) == []


async def test_a_short_request_shows_what_came_before(app: FastAPI, ready: None) -> None:
    ada = await register_actor(app, "Ada")
    pc = Pc(app)
    await set_up(ada)
    await pc.show(("QA Group: Asha", "x", 0))
    await set_up(ada, "QA Group")
    await pc.show(("QA Group: Asha", "Total is wrong on the invoice page", 1))
    await pc.show(("QA Group: Ravi", "@Parth keep this in tracking list", 3))
    [line] = (await today(ada))["checklist"]
    assert "from Asha: Total is wrong" in line["item"]["body"]
    assert (await today(ada))["total_items"] == 1


async def test_a_later_export_adds_nothing_twice(app: FastAPI, ready: None) -> None:
    ada = await register_actor(app, "Ada")
    pc = Pc(app)
    await set_up(ada)
    await pc.show(("QA Group: Asha", "x", 0))
    await set_up(ada, "QA Group")
    # The alerts came a little later than the messages, in another minute.
    await pc.show(
        ("QA Group: Asha", "@Parth please check the cart", 0.1),
        ("QA Group: Asha", "\U0001f4c4 plan.pdf", 4),
    )
    lines = [
        (0, "@Parth please check the cart"),
        (1, "plan.pdf (file attached)"),
        (3, "@Parth please check the footer"),
    ]
    chat = "\n".join(f"{stamp(NOW + timedelta(minutes=m))} - Asha: {text}" for m, text in lines)
    for added in (1, 0):
        done = (await send(ada, zipped(chat, {"plan.pdf": b"%PDF"}))).json()
        assert (done["read"], done["asked"], done["files"]) == (added, added, added)
    page = await today(ada)
    assert len(page["checklist"]) == 2
    [plan] = [i for i in page["items"] if i["title"] == "plan.pdf"]
    assert plan["file"]["name"] == "plan.pdf"


async def pause(app: FastAPI, actor: Actor, minutes: int) -> None:
    """As if the PC had been off until now."""
    async with app.state.sessionmaker() as db:
        await set_workspace(db, str(actor.workspace_id))
        ago = datetime.now(UTC) - timedelta(minutes=minutes)
        await db.execute(update(ChatAlerts).values(seen_at=ago, heard_at=ago))
        await db.commit()


async def test_gaps_are_shown_until_an_export_fills_them(app: FastAPI, ready: None) -> None:
    ada = await register_actor(app, "Ada")
    pc = Pc(app)
    await set_up(ada)
    await pc.show(("QA Group: Asha", "x", 0), ("Ravi", "x", 0))
    await pause(app, ada, 60)
    assert (await today(ada))["alerts"]["status"] == "off"
    await pc.post({"alerts": []})
    assert (await today(ada))["alerts"]["gaps"] == []  # nothing is ticked, so nothing was missed

    await set_up(ada, "QA Group", "Ravi")
    # Phone Link was closed: FORGE runs but sees nothing, and that is a gap too.
    await pause(app, ada, 90)
    last = (NOW - timedelta(minutes=80)).isoformat()
    await pc.post({"alerts": [], "link_open": False, "last_alert_at": last})
    seen = (await today(ada))["alerts"]
    assert (seen["status"], seen["gaps"]) == ("link_closed", [])
    assert datetime.fromisoformat(seen["last_alert_at"]) == NOW - timedelta(minutes=80)
    await pc.post({"alerts": []})
    seen = (await today(ada))["alerts"]
    [gap] = seen["gaps"]
    assert (seen["status"], gap["chats"]) == ("listening", ["QA Group", "Ravi"])
    length = datetime.fromisoformat(gap["until"]) - datetime.fromisoformat(gap["since"])
    assert timedelta(minutes=89) < length < timedelta(minutes=92)

    await send(ada, zipped(f"{stamp(NOW)} - Asha: @Parth please check the cart", {}))
    seen = await today(ada)
    assert seen["alerts"]["gaps"][0]["chats"] == ["Ravi"]
    assert len(seen["checklist"]) == 1
    assert (await ada.client.delete(url(ada, "/gaps"))).json()["gaps"] == []


async def test_refuses_everything_else(app: FastAPI, ready: None) -> None:
    ada = await register_actor(app, "Ada")
    eve = await register_actor(app, "Eve")
    pc = Pc(app)
    await set_up(ada)
    assert (await pc.post({"alerts": []}, key="wrong")).status_code == 404
    assert (await pc.client.post("/api/v1/alerts", json={"alerts": []})).status_code == 404
    bad = await pc.post({"alerts": [{"id": 1, "title": "Asha", "text": "secret words"}]})
    assert bad.status_code == 422
    assert "secret" not in bad.text
    assert (await eve.client.put(url(eve), json={"me": "Eve"})).status_code == 409
    assert (await today(eve))["alerts"] is None
    gone = await ada.client.put(url(ada, "/chats"), json={"name": "Nobody", "picked": True})
    assert gone.status_code == 404
    app.state.settings = app.state.settings.model_copy(update={"local_mode": False})
    assert (await pc.post({"alerts": []})).status_code == 404
    assert (await ada.client.put(url(ada), json={"me": "Ada"})).status_code == 422


@pytest.mark.parametrize(
    ("title", "read"),
    [
        ("Asha", AlertTitle("Asha", False, "Asha")),
        ("Asha (3 messages)", AlertTitle("Asha", False, "Asha")),
        ("QA Group: Asha", AlertTitle("QA Group", True, "Asha")),
        ("QA Group (12 messages): \u200e~ Asha K", AlertTitle("QA Group", True, "~ Asha K")),
        ("Release 2: QA: Asha", AlertTitle("Release 2: QA", True, "Asha")),
        ("WhatsApp", None),
        ("  ", None),
    ],
)
def test_titles(title: str, read: AlertTitle | None) -> None:
    assert alert_title(title) == read


def test_counts_are_not_messages() -> None:
    assert is_summary("5 messages from 2 chats") and is_summary("3 new messages")
    assert not is_summary("3 messages are missing in the report")
