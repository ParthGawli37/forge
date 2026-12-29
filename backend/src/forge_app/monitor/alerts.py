"""New WhatsApp messages from the alerts that Microsoft Phone Link shows on the owner's PC.

``scripts/alerts.ps1`` reads the alerts, because a container can't, and sends them here from the
same PC. It first sends only an alert's title. FORGE asks for the words when the owner ticked that
chat; of other chats it keeps only the name, so they can be ticked. The script proves itself with a
token made from AGENT_LINK_SECRET, which both read from .env.demo.
"""

import hashlib
import hmac
import uuid
from collections import deque
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any

from fastapi import APIRouter, Header, Request
from pydantic import AwareDatetime, BaseModel, Field, ValidationError
from sqlalchemy import text

from forge_app.monitor import chats
from forge_app.platform.auth.dependencies import DbSession
from forge_app.platform.db import set_workspace
from forge_app.settings import Settings
from forge_core.errors import DomainError, InvalidError, NotFoundError
from forge_core.monitor import alerts, chat
from forge_core.monitor.models import ChatAlerts

MAX_ALERTS = 100
MAX_BODY_BYTES = 512 * 1024
CONTEXT = timedelta(minutes=45)
CONTEXT_MESSAGES = 10

_OWNER = text("SELECT workspace_id FROM core_chat_alerts_owner()")

router = APIRouter(tags=["alerts"])


class Alert(BaseModel):
    id: int
    title: str = Field(max_length=1000)
    text: str | None = Field(default=None, max_length=20_000)
    at: AwareDatetime  # local time on the PC, with its offset


class Alerts(BaseModel):
    alerts: list[Alert] = Field(max_length=MAX_ALERTS)
    link_open: bool = True  # Phone Link is running. If the phone is connected can't be seen.
    last_alert_at: AwareDatetime | None = None  # from any app on the phone


class Asked(BaseModel):
    on: bool
    need: list[int] = []  # alerts whose words FORGE wants


class Recent:
    """The last messages of each ticked chat, to show what came before a short request.

    Only in memory: messages that don't need the owner are never stored.
    """

    def __init__(self) -> None:
        self._chats: dict[tuple[uuid.UUID, str], deque[chat.Live]] = {}

    def add(self, workspace_id: uuid.UUID, name: str, new: list[chat.Live]) -> list[chat.Live]:
        """Remember new messages. Returns the earlier ones, marked as old."""
        last = self._chats.setdefault((workspace_id, name), deque(maxlen=CONTEXT_MESSAGES))
        since = min(m.sent_at for m in new) - CONTEXT
        old = [m for m in last if m.sent_at >= since and m not in new]
        last.extend(m for m in new if m not in last)
        return [chat.Live(m.author, m.text, m.sent_at, m.nth, old=True) for m in old]

    def forget(self, workspace_id: uuid.UUID) -> None:
        for key in [k for k in self._chats if k[0] == workspace_id]:
            del self._chats[key]


def token(settings: Settings) -> str:
    secret = settings.agent_link_secret.get_secret_value() if settings.agent_link_secret else ""
    if not secret:
        raise InvalidError("FORGE has no pairing secret. Run forge update on this PC.")
    return hmac.new(secret.encode(), b"forge-alerts-1", hashlib.sha256).hexdigest()


@router.post("/alerts", include_in_schema=False)
async def receive(
    request: Request, db: DbSession, authorization: Annotated[str, Header()] = ""
) -> Asked:
    settings: Settings = request.app.state.settings
    if not settings.local_mode or not settings.agent_link_secret:
        raise NotFoundError("Not found.")
    if not hmac.compare_digest(authorization.encode(), f"Bearer {token(settings)}".encode()):
        raise NotFoundError("Not found.")
    body = await request.body()
    try:
        if len(body) > MAX_BODY_BYTES:
            raise ValueError
        found = Alerts.model_validate_json(body)
    except (ValidationError, ValueError):
        # Without the details, which could hold words from a chat.
        raise InvalidError("FORGE couldn't read these alerts.") from None

    workspace_id = await db.scalar(_OWNER)
    if workspace_id is None:
        return Asked(on=False)
    await set_workspace(db, str(workspace_id))
    read = [(a, t) for a in found.alerts if (t := chat.alert_title(a.title))]
    names = {t.chat: (t.group, a.at) for a, t in read}
    setup = await alerts.heard(
        db,
        workspace_id,
        names,
        link_open=found.link_open,
        last_alert_at=found.last_alert_at,
    )
    if setup is None:  # pragma: no cover - turned off just now
        return Asked(on=False)
    me, user_id, picked = setup.me, setup.created_by, alerts.picked(setup)
    need = []
    ready: dict[str, list[chat.Live]] = {}
    groups: dict[str, bool] = {}
    for a, t in read:
        if t.chat not in picked:
            continue
        if a.text is None:
            need.append(a.id)
        elif not chat.is_summary(a.text):
            groups[t.chat] = t.group
            ready.setdefault(t.chat, []).append(chat.Live(t.author, a.text, a.at))
    recent: Recent = request.app.state.recent_alerts
    for name, messages in ready.items():
        try:
            await chats.add_live(
                db,
                workspace_id,
                user_id,
                name=name,
                me=me,
                group=groups[name],
                messages=[*recent.add(workspace_id, name, messages), *messages],
                approximate=True,
            )
        except DomainError:
            continue  # too many chats: the Today page says so when one is ticked
    if ready:
        request.app.state.clickup.wake()
    return Asked(on=True, need=need)


def state_of(setup: ChatAlerts) -> dict[str, Any]:
    """For the Today page. It says only what this PC knows."""
    now = datetime.now(UTC)
    if setup.heard_at is None or now - setup.heard_at > alerts.GAP:
        status = "off"
    else:
        status = "listening" if setup.link_open else "link_closed"
    return {
        "me": setup.me,
        "status": status,
        "seen_at": setup.seen_at,
        "last_alert_at": setup.last_alert_at,
        "gaps": list(reversed(setup.gaps)),
        "chats": sorted(setup.chats, key=lambda c: (not c["picked"], c["name"].casefold())),
    }
