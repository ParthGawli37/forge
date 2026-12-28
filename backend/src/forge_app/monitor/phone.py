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
from typing import Annotated, Any, Literal
from zoneinfo import ZoneInfo

import segno
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from fastapi import APIRouter, Request, Response
from pydantic import AfterValidator, BaseModel, Field, ValidationError, field_validator
from sqlalchemy.ext.asyncio import AsyncSession

from forge_app.monitor import chats
from forge_app.monitor.uploads import MAX_BYTES, Kind, PhoneUploads, has_backup_key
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


def _one_line(value: str) -> str:
    name = " ".join(value.replace("\x00", "").split())
    if not name:
        raise ValueError("a chat needs a name")
    return name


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
    def _name(cls, value: str) -> str:
        return _one_line(value)


class Delivery(BaseModel):
    counter: int = Field(gt=0, lt=2**63)
    zone: str = Field(max_length=64)
    messages: list[PhoneMessage] = Field(max_length=MAX_MESSAGES)


class Part(BaseModel):
    """A part of a file. It stands before the part's bytes, on a line of its own."""

    counter: int = Field(gt=0, lt=2**63)
    kind: Kind
    stamp: str = Field(min_length=1, max_length=100)  # tells one night's backup from the next
    size: int = Field(ge=0)  # of the whole file. 0: a wanted file that isn't on the phone
    offset: int = Field(ge=0)
    zone: str = Field(default="UTC", max_length=64)
    chats: list[Annotated[str, Field(min_length=1, max_length=200), AfterValidator(_one_line)]] = (
        Field(default=[], max_length=200)
    )  # the ones ticked on the phone. Only these are read from a backup.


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


class _Sealed:
    """A request only the paired phone can have made, and the way to answer it."""

    def __init__(
        self, settings: Settings, workspace_id: uuid.UUID, phone_id: uuid.UUID, body: bytes
    ) -> None:
        missing = NotFoundError("Not found.")
        if not settings.local_mode or not settings.agent_link_secret:
            raise missing
        self._ids = workspace_id, phone_id
        self._key = phone_key(settings, workspace_id, phone_id)
        self._body = body
        try:
            self.opened = open_delivery(self._key, workspace_id, phone_id, body)
        except InvalidTag:
            raise missing from None

    def answer(self, **values: Any) -> Response:
        sealed = seal_answer(self._key, *self._ids, self._body, values)
        return Response(sealed, media_type="application/octet-stream")

    async def phone(self, db: AsyncSession, counter: int) -> Phone | Response:
        """The phone, or the answer when this request must not count."""
        await set_workspace(db, str(self._ids[0]))
        phone = await monitor.get_phone(db, *self._ids)
        if phone is None:
            return self.answer(ok=False, reason="disconnected")
        if not await monitor.accept_delivery(db, *self._ids, counter):
            return self.answer(ok=False, reason="old", counter=phone.counter)
        return phone


@router.post(PATH, include_in_schema=False)
async def receive(
    request: Request, db: DbSession, workspace_id: uuid.UUID, phone_id: uuid.UUID
) -> Response:
    settings: Settings = request.app.state.settings
    sealed = _Sealed(settings, workspace_id, phone_id, await request.body())
    try:
        delivery = Delivery.model_validate_json(sealed.opened)
        zone = ZoneInfo(delivery.zone)
    except (ValidationError, KeyError, ValueError, OSError):
        return sealed.answer(ok=False, reason="unreadable")
    phone = await sealed.phone(db, delivery.counter)
    if isinstance(phone, Response):
        return phone

    by_chat: defaultdict[tuple[str, bool], list[chat.Live]] = defaultdict(list)
    for m in delivery.messages:
        sent_at = datetime.fromtimestamp(m.at / 1000, UTC).astimezone(zone)
        by_chat[m.chat, m.group].append(chat.Live(m.author, m.text, sent_at, m.nth, m.old))
    needed = 0
    problems = []
    uploads: PhoneUploads = request.app.state.phone_uploads
    for (name, group), messages in by_chat.items():
        try:
            added = await chats.add_live(
                db,
                workspace_id,
                phone.created_by,
                name=name,
                me=phone.me,
                group=group,
                messages=messages,
            )
            needed += added.needed
            uploads.want(phone_id, added.files)
        except DomainError as error:
            problems.append(str(error))
    request.app.state.clickup.wake()
    files = uploads.wanted(phone_id) if settings.files_dir else []
    return sealed.answer(ok=True, needed=needed, problems=problems[:3], files=files)


@router.post(PATH + "/part", include_in_schema=False)
async def receive_part(
    request: Request, db: DbSession, workspace_id: uuid.UUID, phone_id: uuid.UUID
) -> Response:
    """A part of WhatsApp's backup, or of a document that a message came with."""
    settings: Settings = request.app.state.settings
    sealed = _Sealed(settings, workspace_id, phone_id, await request.body())
    head, _, data = sealed.opened.partition(b"\n")
    try:
        part = Part.model_validate_json(head)
        zone = ZoneInfo(part.zone)
    except (ValidationError, KeyError, ValueError, OSError):
        return sealed.answer(ok=False, reason="unreadable")
    phone = await sealed.phone(db, part.counter)
    if isinstance(phone, Response):
        return phone
    uploads: PhoneUploads = request.app.state.phone_uploads
    if part.kind == "file":
        if not uploads.is_wanted(phone_id, part.stamp):
            return sealed.answer(ok=False, reason="not_wanted")
    elif not has_backup_key(settings):
        return sealed.answer(ok=False, reason="no_key")
    if part.size == 0 or part.size > MAX_BYTES[part.kind]:
        uploads.not_there(phone_id, part.stamp)
        return sealed.answer(ok=False, reason="not_wanted")
    have, path = await uploads.add(phone_id, part.kind, part.stamp, part.size, part.offset, data)
    if path is not None:
        if part.kind == "file":
            await uploads.finish_file(workspace_id, phone_id, part.stamp, path)
        elif part.kind == "contacts":
            await uploads.finish_contacts(phone_id, path)
        else:
            uploads.finish_backup(workspace_id, phone_id, path, chosen=part.chats, zone=zone)
    return sealed.answer(ok=True, have=have)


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
