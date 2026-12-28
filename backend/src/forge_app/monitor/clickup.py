"""Sends checklist lines to one ClickUp list and keeps "done" the same on both sides.

FORGE creates tasks and changes the status of tasks it created. It never deletes a task, and never
changes one it didn't create. Everything goes to ``api.clickup.com`` and nowhere else.
"""

import asyncio
import contextlib
import logging
import re
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from forge_app.platform.db import set_workspace
from forge_app.settings import Settings
from forge_core.errors import InvalidError
from forge_core.monitor import tasks
from forge_core.monitor.models import TaskList
from forge_core.monitor.tasks import Outgoing

logger = logging.getLogger(__name__)

API = "https://api.clickup.com/api/v2/"
SITE = "https://app.clickup.com/"
TIMEOUT_SECONDS = 20
SYNC_EVERY_SECONDS = 60
SYNC_TIMEOUT_SECONDS = 50  # less than SYNC_EVERY_SECONDS, so syncs never overlap
IDLE_SECONDS = 15
OVERLAP = timedelta(minutes=5)  # for a PC clock that runs ahead of ClickUp's
LOOK_BACK = timedelta(days=31)  # after connecting a list again
MAX_PAGES = 20

_LIST_LINK = re.compile(r"/(?:li|list)/(\d{3,30})(?:[/?#]|$)|/l/(?:[\w-]*/)?6-(\d{3,30})-\d+")
_TASK_ID = re.compile(r"[A-Za-z0-9_-]{1,40}")
_CLAIM = text("SELECT workspace_id FROM core_claim_task_lists(:every, 5)")


class ClickUpError(Exception):
    """A sync failed. The message is shown to the user and never contains the token."""


class _GoneError(ClickUpError):
    pass


class _RefusedError(ClickUpError):
    """ClickUp answered and did not make the change."""


class _NotAcceptedError(_RefusedError):
    """This one change was wrong; others may still work."""


def clickup_state(settings: Settings) -> str:
    """ready, needs_local_mode, needs_token or bad_token. The token is the owner's own."""
    if not settings.local_mode:
        return "needs_local_mode"
    value = settings.clickup_token.get_secret_value().strip() if settings.clickup_token else ""
    if not value:
        return "needs_token"
    return "ready" if re.fullmatch(r"pk_\w+", value) else "bad_token"


def list_number(link: str) -> str:
    """The list's number from a link copied in ClickUp, or the number itself."""
    value = link.strip()
    if re.fullmatch(r"\d{3,30}", value):
        return value
    match = _LIST_LINK.search(value) if value.startswith(SITE) else None
    if match is None:
        raise InvalidError(
            "Paste the link of a ClickUp list: in ClickUp, use Copy link in the list's menu."
        )
    return match[1] or match[2]


@dataclass(frozen=True, slots=True)
class ListInfo:
    name: str
    open_status: str
    done_status: str


def _is_done(status: Any) -> bool:
    return isinstance(status, dict) and status.get("type") in ("done", "closed")


def _millis(when: datetime) -> int:
    return int(when.timestamp() * 1000)


def reference(line_id: uuid.UUID) -> str:
    return f"FORGE ref {line_id}"


def task_body(out: Outgoing, *, with_text: bool) -> dict[str, Any]:
    """What ClickUp gets for a line. Plain text, so a chat message can't add formatting."""
    line, item = out.line, out.item
    parts = []
    if item is not None and out.source is not None:
        place = "WhatsApp" if out.source.kind == "whatsapp" else "GitHub"
        sender = f", from {item.author}" if item.author else ""
        parts.append(f"{place}: {out.source.name}{sender}")
        if item.url:
            parts.append(item.url)
        if with_text and item.kind == "message":
            parts.append(item.body or item.title)
        elif with_text and item.body:
            parts.append(item.body)
    parts.append(reference(line.id))
    title = line.title
    if not with_text and item is not None and item.kind == "message" and out.source is not None:
        title = f"WhatsApp message in {out.source.name}"
    body: dict[str, Any] = {"name": title, "description": "\n\n".join(parts)}
    if line.due_at is not None:
        body |= {"due_date": _millis(line.due_at), "due_date_time": True}
    return body


class ClickUp:
    """The few ClickUp calls FORGE makes."""

    def __init__(self, http: httpx.AsyncClient, list_id: str) -> None:
        self.http = http
        self.list_id = list_id

    @classmethod
    @contextlib.asynccontextmanager
    async def open(
        cls, token: str, list_id: str, transport: httpx.AsyncBaseTransport | None
    ) -> "AsyncIterator[ClickUp]":
        async with httpx.AsyncClient(
            base_url=API,
            headers={"Authorization": token, "User-Agent": "forge-monitor"},
            transport=transport,  # tests pass httpx.MockTransport; None means the network
            timeout=TIMEOUT_SECONDS,
        ) as http:
            yield cls(http, list_id)

    async def _call(self, method: str, path: str, **kwargs: Any) -> dict[str, Any]:
        try:
            response = await self.http.request(method, path, **kwargs)
        except httpx.HTTPError as exc:
            raise ClickUpError("FORGE could not reach ClickUp.") from exc
        code = response.status_code
        if code == 200:
            try:
                found = response.json()
            except ValueError:
                found = None
            if isinstance(found, dict):
                return found
            raise ClickUpError("ClickUp sent an answer FORGE could not read.")
        if code == 401:
            raise _RefusedError(
                "ClickUp refused this. Check the token, and that you can open this list."
            )
        if code == 429:
            raise _RefusedError("ClickUp's request limit is used up. FORGE will try again soon.")
        if code == 404:
            raise _GoneError("ClickUp can't find that list. Check the link.")
        if code < 500:
            raise _NotAcceptedError(f"ClickUp did not accept the change ({code}).")
        raise ClickUpError(f"ClickUp answered with an error ({code}).")

    async def info(self) -> ListInfo:
        found = await self._call("GET", f"list/{self.list_id}")
        statuses = [s for s in found.get("statuses") or [] if isinstance(s, dict)]
        statuses.sort(key=lambda s: s.get("orderindex") or 0)
        done = [str(s["status"]) for s in statuses if s.get("type") == "done"]
        closed = [str(s["status"]) for s in statuses if s.get("type") == "closed"]
        still_open = [str(s["status"]) for s in statuses if not _is_done(s)]
        if not (done or closed) or not still_open:
            raise ClickUpError("That ClickUp list has no open and closed status to use.")
        name = str(found.get("name") or "ClickUp list")
        return ListInfo(name, still_open[0], (closed or done)[0])

    async def my_id(self) -> int | None:
        user = (await self._call("GET", "user")).get("user")
        number = user.get("id") if isinstance(user, dict) else None
        return number if isinstance(number, int) else None

    async def changed(self, **since: int) -> list[dict[str, Any]]:
        """Tasks of the list changed or created since a time, closed ones and subtasks included."""
        found: list[dict[str, Any]] = []
        for page in range(MAX_PAGES):
            params = {
                "page": page,
                "include_closed": "true",
                "subtasks": "true",
                "order_by": "updated",
                **since,
            }
            answer = await self._call("GET", f"list/{self.list_id}/task", params=params)
            rows = [t for t in answer.get("tasks") or [] if isinstance(t, dict)]
            found += rows
            if answer.get("last_page") is True or not rows:
                return found
        raise ClickUpError("Too many tasks changed at once in this ClickUp list.")

    async def create(self, body: dict[str, Any]) -> tuple[str, str]:
        task = await self._call("POST", f"list/{self.list_id}/task", json=body)
        return _task_link(task)

    async def set_status(self, task_id: str, status: str) -> None:
        await self._call("PUT", f"task/{task_id}", json={"status": status})


def _task_link(task: dict[str, Any]) -> tuple[str, str]:
    task_id, url = str(task.get("id") or ""), str(task.get("url") or "")
    if not _TASK_ID.fullmatch(task_id):
        raise ClickUpError("ClickUp sent an answer FORGE could not read.")
    return task_id, url if url.startswith(SITE) and len(url) <= 500 else ""


class ClickUpSync:
    def __init__(self, app_state: Any) -> None:
        self._state = app_state  # read on every use, so tests can swap the session factory
        self.transport: httpx.AsyncBaseTransport | None = None
        self._wake = asyncio.Event()
        self._task: asyncio.Task[None] | None = None

    def wake(self) -> None:
        self._wake.set()

    def _token(self) -> str:
        settings: Settings = self._state.settings
        if clickup_state(settings) != "ready" or settings.clickup_token is None:
            return ""
        return settings.clickup_token.get_secret_value().strip()

    async def look_up(self, link: str) -> tuple[str, ListInfo]:
        """Check a list before it is connected. Sends nothing to it."""
        token = self._token()
        if not token:
            raise InvalidError("Add your ClickUp token first.")
        number = list_number(link)
        try:
            async with ClickUp.open(token, number, self.transport) as clickup:
                return number, await clickup.info()
        except ClickUpError as exc:
            raise InvalidError(str(exc)) from None

    @contextlib.asynccontextmanager
    async def _db(self, workspace_id: uuid.UUID) -> AsyncIterator[AsyncSession]:
        async with self._state.sessionmaker() as db:
            await set_workspace(db, str(workspace_id))
            yield db

    async def run_once(self) -> int:
        """Sync the lists that are due. Returns how many."""
        token = self._token()
        if not token:
            return 0
        async with self._state.sessionmaker() as db:
            due = (await db.scalars(_CLAIM, {"every": SYNC_EVERY_SECONDS})).all()
            await db.commit()
        for workspace_id in due:
            async with self._db(workspace_id) as db:
                target = await tasks.get_list(db, workspace_id)
            if target is not None:
                await self._sync(token, workspace_id, target)
        return len(due)

    async def _sync(self, token: str, workspace_id: uuid.UUID, target: TaskList) -> None:
        started, error, finished = datetime.now(UTC), None, False
        try:
            async with (
                asyncio.timeout(SYNC_TIMEOUT_SECONDS),
                ClickUp.open(token, target.list_id, self.transport) as clickup,
            ):
                info = await clickup.info()
                await self._pull(clickup, workspace_id, target)
                stuck = await self._push_done(clickup, workspace_id, info)
                await self._push_new(clickup, workspace_id, target)
                finished = True
                if stuck:
                    error = f"{stuck} tasks could not be updated. Set their status in ClickUp."
        except ClickUpError as exc:
            error = str(exc)
        except TimeoutError:
            error = "ClickUp took too long to answer. FORGE will try again soon."
        except Exception:
            logger.exception("clickup sync failed")
            error = "FORGE could not sync with ClickUp."
        async with self._db(workspace_id) as db:
            await tasks.finish_sync(
                db,
                workspace_id,
                target.list_id,
                synced_at=started if finished else None,
                error=error,
            )

    async def _pull(self, clickup: ClickUp, workspace_id: uuid.UUID, target: TaskList) -> None:
        if target.synced_at is None and not await self._has_tasks(workspace_id, target.list_id):
            return
        since = target.synced_at - OVERLAP if target.synced_at else datetime.now(UTC) - LOOK_BACK
        changed = await clickup.changed(date_updated_gt=_millis(since))
        done = {str(t.get("id")): _is_done(t.get("status")) for t in changed}
        async with self._db(workspace_id) as db:
            await tasks.apply_changes(db, workspace_id, target.list_id, done)

    async def _has_tasks(self, workspace_id: uuid.UUID, list_id: str) -> bool:
        async with self._db(workspace_id) as db:
            return await tasks.has_tasks(db, workspace_id, list_id)

    async def _push_done(self, clickup: ClickUp, workspace_id: uuid.UUID, info: ListInfo) -> int:
        """Returns how many tasks ClickUp would not update."""
        stuck = 0
        async with self._db(workspace_id) as db:
            changed = await tasks.changed_here(db, workspace_id, clickup.list_id)
        for line_id, task_id, done in changed:
            gone = False
            try:
                await clickup.set_status(task_id, info.done_status if done else info.open_status)
            except _GoneError:
                gone = True
            except _NotAcceptedError:  # moved to a list with other statuses
                stuck += 1
                continue
            async with self._db(workspace_id) as db:
                if gone:
                    await tasks.task_gone(db, workspace_id, line_id)
                else:
                    await tasks.agreed(db, workspace_id, line_id, done)
        return stuck

    async def _push_new(self, clickup: ClickUp, workspace_id: uuid.UUID, target: TaskList) -> None:
        async with self._db(workspace_id) as db:
            waiting = await tasks.to_send(db, workspace_id, target.list_id)
        if not waiting:
            return
        me = await clickup.my_id()
        for out in waiting:
            line = out.line
            if line.task_sent_at is not None and await self._found(clickup, workspace_id, out):
                continue
            body = task_body(out, with_text=target.with_text)
            if me is not None:
                body["assignees"] = [me]
            async with self._db(workspace_id) as db:
                await tasks.sending(db, workspace_id, line.id)
            try:
                task_id, url = await clickup.create(body)
            except (_RefusedError, _GoneError):
                async with self._db(workspace_id) as db:
                    await tasks.not_sent(db, workspace_id, line.id)
                raise
            async with self._db(workspace_id) as db:
                await tasks.sent(db, workspace_id, line.id, target.list_id, task_id, url)

    async def _found(self, clickup: ClickUp, workspace_id: uuid.UUID, out: Outgoing) -> bool:
        """An earlier attempt got no answer: did ClickUp make the task after all?"""
        assert out.line.task_sent_at is not None  # noqa: S101 - checked by the caller
        mark = reference(out.line.id)
        since = _millis(out.line.task_sent_at - OVERLAP)
        for task in await clickup.changed(date_created_gt=since):
            if mark in str(task.get("description") or task.get("text_content") or ""):
                task_id, url = _task_link(task)
                async with self._db(workspace_id) as db:
                    await tasks.sent(
                        db,
                        workspace_id,
                        out.line.id,
                        clickup.list_id,
                        task_id,
                        url,
                        done=_is_done(task.get("status")),
                    )
                return True
        return False

    async def _serve(self) -> None:
        while True:
            self._wake.clear()  # before claiming, so a wake during the claim is not lost
            try:
                await self.run_once()
            except Exception:
                logger.exception("clickup sync loop failed")
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self._wake.wait(), timeout=IDLE_SECONDS)

    def start(self) -> None:
        if self._task is None:
            self._task = asyncio.create_task(self._serve(), name="forge-clickup")

    async def stop(self) -> None:
        if self._task is not None:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
            self._task = None
