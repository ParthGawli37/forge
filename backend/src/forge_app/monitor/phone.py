"""New WhatsApp messages from the owner's own Android phone (the app in ``android/``).

The phone reaches this PC over the local network, where FORGE has no certificate. So every delivery
and every answer is sealed with AES-256-GCM, using a key that only the phone and this PC have. The
phone gets it by scanning a QR code on the Today page. FORGE doesn't store the key: it is made from
AGENT_LINK_SECRET and the phone's id, and it stops working when the phone's row is deleted.
"""

import hashlib
import hmac
import json
import re
import secrets
import uuid
from base64 import urlsafe_b64encode
from collections import defaultdict
from datetime import UTC, datetime
from typing import Any, Literal
from zoneinfo import ZoneInfo

import segno
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, Field, ValidationError, field_validator

from forge_app.monitor import chats
from forge_app.platform.auth.dependencies import DbSession
from forge_app.platform.db import set_workspace
from forge_app.settings import Settings
from forge_core.errors import DomainError, InvalidError, NotFoundError
from forge_core.monitor import chat, triage
from forge_core.monitor import service as monitor
from forge_core.monitor.models import Phone

NONCE_BYTES = 12
MAX_MESSAGES = 200
FORMAT = "forge-phone:1:"
# Caddy passes only this path to the API on the port the phone uses.
PATH = "/phone/{workspace_id}/{phone_id}"

_ADDRESS = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9.-]{0,251}[A-Za-z0-9])?(?::\d{1,5})?")

router = APIRouter(tags=["phone"])


class PhoneMessage(BaseModel):
    chat: str = Field(min_length=1, max_length=200)
    group: bool
    author: str = Field(min_length=1, max_length=200)
    text: str = Field(min_length=1, max_length=20_000)
    at: int = Field(gt=0, lt=10**13)  # milliseconds since 1970
    nth: int = Field(default=1, ge=1, le=10_000)
    old: bool = False

    @field_validator("chat")
    @classmethod
    def _one_line(cls, value: str) -> str:
        name = " ".join(value.replace("\x00", "").split())
        if not name:
            raise ValueError("a chat needs a name")
        return name


class Delivery(BaseModel):
    counter: int = Field(gt=0, lt=2**63)
    zone: str = Field(max_length=64)
    messages: list[PhoneMessage] = Field(max_length=MAX_MESSAGES)


def phone_state(settings: Settings) -> Literal["ready", "needs_local_mode", "needs_setup"]:
    """``needs_setup``: the phone has no way in until ``forge phone on`` was run on this PC."""
    if not settings.local_mode:
        return "needs_local_mode"
    return "ready" if settings.agent_link_secret and addresses(settings) else "needs_setup"


def addresses(settings: Settings) -> list[str]:
    parts = [part.strip() for part in settings.phone_addresses.split(",")]
    return [part for part in parts if _ADDRESS.fullmatch(part)][:8]


def phone_key(settings: Settings, workspace_id: uuid.UUID, phone_id: uuid.UUID) -> bytes:
    if settings.agent_link_secret is None or not settings.agent_link_secret.get_secret_value():
        raise InvalidError("FORGE has no pairing secret. Run forge update on this PC.")
    secret = settings.agent_link_secret.get_secret_value().encode()
    return hmac.new(
        secret, b"forge-phone-key-1" + workspace_id.bytes + phone_id.bytes, hashlib.sha256
    ).digest()


def pairing_code(settings: Settings, workspace_id: uuid.UUID, phone_id: uuid.UUID) -> str:
    """Everything the phone needs. Whoever has this can send messages as the phone."""
    details = {
        "w": str(workspace_id),
        "p": str(phone_id),
        "k": urlsafe_b64encode(phone_key(settings, workspace_id, phone_id)).decode(),
        "a": addresses(settings),
    }
    return FORMAT + urlsafe_b64encode(json.dumps(details).encode()).decode()


def qr_image(code: str) -> str:
    uri: str = segno.make(code, error="l", micro=False).svg_data_uri(
        scale=6, border=4, dark="#000", light="#fff"
    )
    return uri


def _bound_to(direction: str, workspace_id: uuid.UUID, phone_id: uuid.UUID) -> bytes:
    return f"forge-phone-1|{direction}|{workspace_id}|{phone_id}".encode()


def open_delivery(key: bytes, workspace_id: uuid.UUID, phone_id: uuid.UUID, body: bytes) -> bytes:
    """Raises ``InvalidTag`` unless the phone sealed exactly this."""
    if len(body) < NONCE_BYTES + 16:
        raise InvalidTag
    nonce, sealed = body[:NONCE_BYTES], body[NONCE_BYTES:]
    return AESGCM(key).decrypt(nonce, sealed, _bound_to("in", workspace_id, phone_id))


def seal_answer(
    key: bytes, workspace_id: uuid.UUID, phone_id: uuid.UUID, body: bytes, answer: dict[str, Any]
) -> bytes:
    """Bound to the delivery it answers, so nobody else can tell the phone it arrived."""
    nonce = secrets.token_bytes(NONCE_BYTES)
    bound = _bound_to("out", workspace_id, phone_id) + b"|" + body[:NONCE_BYTES]
    return nonce + AESGCM(key).encrypt(nonce, json.dumps(answer).encode(), bound)


@router.post(PATH, include_in_schema=False)
async def receive(
    request: Request, db: DbSession, workspace_id: uuid.UUID, phone_id: uuid.UUID
) -> Response:
    settings: Settings = request.app.state.settings
    missing = NotFoundError("Not found.")
    if not settings.local_mode or not settings.agent_link_secret:
        raise missing
    key = phone_key(settings, workspace_id, phone_id)
    body = await request.body()
    try:
        opened = open_delivery(key, workspace_id, phone_id, body)
    except InvalidTag:
        raise missing from None

    def answer(**values: Any) -> Response:
        sealed = seal_answer(key, workspace_id, phone_id, body, values)
        return Response(sealed, media_type="application/octet-stream")

    try:
        delivery = Delivery.model_validate_json(opened)
        zone = ZoneInfo(delivery.zone)
    except (ValidationError, KeyError, ValueError, OSError):
        return answer(ok=False, reason="unreadable")

    await set_workspace(db, str(workspace_id))
    phone = await monitor.get_phone(db, workspace_id, phone_id)
    if phone is None:
        return answer(ok=False, reason="disconnected")
    if not await monitor.accept_delivery(db, workspace_id, phone_id, delivery.counter):
        return answer(ok=False, reason="old", counter=phone.counter)

    by_chat: defaultdict[tuple[str, bool], list[chat.Live]] = defaultdict(list)
    for m in delivery.messages:
        sent_at = datetime.fromtimestamp(m.at / 1000, UTC).astimezone(zone)
        by_chat[m.chat, m.group].append(chat.Live(m.author, m.text, sent_at, m.nth, m.old))
    needed = 0
    problems = []
    for (name, group), messages in by_chat.items():
        try:
            needed += await chats.add_live(
                db,
                workspace_id,
                phone.created_by,
                name=name,
                me=phone.me,
                group=group,
                messages=messages,
            )
        except DomainError as error:
            problems.append(str(error))
    request.app.state.clickup.wake()
    return answer(ok=True, needed=needed, problems=problems[:3])


async def connect(
    settings: Settings, db: DbSession, workspace_id: uuid.UUID, user_id: uuid.UUID, me: str
) -> tuple[Phone, str]:
    """A new phone and the code to scan with it."""
    if phone_state(settings) != "ready":
        raise InvalidError("Run forge phone on on this PC first.")
    names = triage.split_names(me)
    if not names:
        raise InvalidError("Write your name as others see it in WhatsApp.")
    phone = await monitor.add_phone(db, workspace_id, user_id, ", ".join(names))
    return phone, pairing_code(settings, workspace_id, phone.id)
