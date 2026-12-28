"""Chat exports read from the Inbox folder. Every chat here is made up."""

import io
import os
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI

from forge_app.monitor.files import ForgeFolder
from forge_app.monitor.inbox import _delete
from tests.integration.helpers import Actor, register_actor
from tests.integration.test_monitor import NOW, send, stamp, today, zipped

pytestmark = [pytest.mark.anyio, pytest.mark.integration]

NAME = "WhatsApp Chat with QA Group.zip"


def chat(*texts: str) -> str:
    start = NOW - timedelta(minutes=50)
    return "\n".join(
        f"{stamp(start + timedelta(minutes=n))} - Asha: {text}" for n, text in enumerate(texts)
    )


ASK = zipped(chat("@Parth please check"), {})


async def set_up(actor: Actor, **over: Any) -> Any:
    body = {"me": "Parth Gavli", "timezone": "UTC", "remind_at": "18:00", **over}
    return await actor.client.put(f"/api/v1/w/{actor.workspace_id}/monitor/inbox", json=body)


async def look(app: FastAPI, times: int = 2) -> int:
    return sum([await app.state.inbox.run_once() for _ in range(times)])


@pytest.fixture
def inbox(app: FastAPI, tmp_path: Path) -> Path:
    app.state.settings = app.state.settings.model_copy(
        update={"local_mode": True, "files_dir": tmp_path / "Forge"}
    )
    path = tmp_path / "Forge" / "Inbox"
    path.mkdir(parents=True)
    return path


async def test_exports_are_read_and_deleted(app: FastAPI, inbox: Path) -> None:
    ada = await register_actor(app, "Ada")
    export = inbox / NAME
    export.write_bytes(zipped(chat("Lunch!", "@Parth please check the cart"), {}))
    (inbox / "WhatsApp Chat with Team (1).txt").write_text(chat("someone please check"))
    (inbox / "photo.jpg").write_bytes(b"x")
    assert await look(app) == 0 and export.exists()  # not set up, so FORGE touches nothing
    assert (await set_up(ada)).status_code == 200

    assert await look(app) == 2
    assert [p.name for p in inbox.iterdir()] == ["photo.jpg"]
    page = await today(ada)
    assert [line["title"] for line in page["checklist"]] == ["@Parth please check the cart"]
    assert [i["title"] for i in page["unsure"]] == ["someone please check"]
    box = page["inbox"]
    assert box["remind_at"] == "18:00:00" and box["read_at"]
    found = {r["name"]: (r["read"], r["asked"], r["unsure"], r["error"]) for r in box["results"]}
    assert found == {"QA Group": (2, 1, 0, ""), "Team": (1, 0, 1, "")}


async def test_a_file_still_being_copied_is_left_alone(app: FastAPI, inbox: Path) -> None:
    ada = await register_actor(app, "Ada")
    await set_up(ada)
    export = inbox / NAME
    for size in (10, 60, len(ASK)):
        export.write_bytes(ASK[:size])
        assert await look(app, 1) == 0
        assert export.exists()
    assert await look(app, 1) == 1
    assert (await today(ada))["inbox"]["results"][0]["error"] == ""


async def test_an_export_that_fails_stays_until_it_changes(app: FastAPI, inbox: Path) -> None:
    ada = await register_actor(app, "Ada")
    await set_up(ada)
    export = inbox / NAME
    export.write_bytes(b"not a zip")
    (inbox / "notes.txt").write_text("my notes")
    assert await look(app, 3) == 0
    assert (inbox / "notes.txt").read_text() == "my notes"
    assert export.read_bytes() == b"not a zip"
    box = (await today(ada))["inbox"]
    assert {r["name"] for r in box["results"]} == {NAME, "notes.txt"}
    assert all(r["error"] for r in box["results"])
    assert box["read_at"] is None

    export.write_bytes(ASK)
    assert await look(app) == 1
    results = (await today(ada))["inbox"]["results"]
    assert [r["name"] for r in results] == ["QA Group", "notes.txt"]


async def test_an_unexpected_error_deletes_nothing(
    app: FastAPI, inbox: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ada = await register_actor(app, "Ada")
    await set_up(ada)
    (inbox / NAME).write_bytes(ASK)

    async def broken(*_: object, **__: object) -> None:
        raise RuntimeError("Lunch")

    monkeypatch.setattr("forge_app.monitor.chats.import_chat", broken)
    assert await look(app, 3) == 0
    assert (inbox / NAME).exists()
    [result] = (await today(ada))["inbox"]["results"]
    assert "try again" in result["error"] and "Lunch" not in result["error"]


def test_only_the_export_that_was_read_is_deleted(tmp_path: Path) -> None:
    export = tmp_path / NAME
    export.write_bytes(b"new")
    assert _delete(export, (1, 1)) and export.exists()  # a newer one took its place
    stat = export.stat()
    assert _delete(export, (stat.st_size, stat.st_mtime_ns)) and not export.exists()
    assert _delete(export, (1, 1))


async def test_links_are_not_followed(app: FastAPI, inbox: Path, tmp_path: Path) -> None:
    ada = await register_actor(app, "Ada")
    await set_up(ada)
    outside = tmp_path / "outside.zip"
    outside.write_bytes(ASK)
    os.symlink(outside, inbox / NAME)
    assert await look(app, 3) == 0
    assert outside.exists()


async def test_one_workspace_has_the_folder(app: FastAPI, inbox: Path) -> None:
    ada, bob = await register_actor(app, "Ada"), await register_actor(app, "Bob")
    for wrong in ({"me": " , "}, {"timezone": "Mars/One"}, {"remind_at": "soon"}):
        assert (await set_up(ada, **wrong)).status_code == 422
    assert (await set_up(ada)).status_code == 200
    assert (await set_up(ada, me="Parth", remind_at=None)).json()["remind_at"] is None
    assert (await set_up(bob)).status_code == 409
    url = f"/api/v1/w/{ada.workspace_id}/monitor/inbox"
    assert (await ada.client.delete(url)).status_code == 204
    assert (await today(ada))["inbox"] is None
    assert (await set_up(bob)).status_code == 200
    app.state.settings = app.state.settings.model_copy(update={"local_mode": False})
    assert (await set_up(bob)).status_code == 422


async def test_an_upload_counts_as_the_daily_export(app: FastAPI, inbox: Path) -> None:
    ada = await register_actor(app, "Ada")
    await set_up(ada)
    assert (await send(ada, ASK)).status_code == 200
    box = (await today(ada))["inbox"]
    assert box["read_at"] and box["results"][0]["name"] == "QA Group"


def test_saved_files_never_land_in_the_inbox(tmp_path: Path) -> None:
    path, _ = ForgeFolder(tmp_path).save("inbox", "2026-12-28", "a.zip", io.BytesIO(b"x"))
    assert path == "inbox chat/2026-12-28/a.zip"
