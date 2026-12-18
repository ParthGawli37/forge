"""Actors and tokens: create, change, revoke, and resolve a bearer token to an actor.

Every query here names the workspace: ``app_`` tables have no row-level security (a token is
resolved before any workspace is chosen), so the filter in this module is the isolation.
"""

import hashlib
import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import cast

from sqlalchemy import ColumnElement, and_, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from forge_app.platform.actors.models import Actor, ActorGrant, ActorKind, ActorToken
from forge_app.platform.auth.models import User
from forge_app.platform.errors import ConflictError, NotFoundError
from forge_app.platform.workspaces.models import Membership
from forge_core.capabilities import Grant
from forge_core.runtime.service import audit

TOKEN_PREFIX = "fgt_"  # noqa: S105 (a public marker, not a secret)
# Shown in lists so tokens can be told apart: "fgt_" plus 8 characters of the secret.
SHOWN_PREFIX_LENGTH = len(TOKEN_PREFIX) + 8
MAX_TOKENS_PER_ACTOR = 10
TOUCH_INTERVAL = timedelta(minutes=5)


def _now() -> datetime:
    return datetime.now(UTC)


def new_token() -> str:
    """256 bits from the OS CSPRNG, with a recognisable prefix for secret scanners."""
    return TOKEN_PREFIX + secrets.token_urlsafe(32)


def hash_token(token: str) -> bytes:
    return hashlib.sha256(token.encode()).digest()


@dataclass(frozen=True)
class ActorSummary:
    actor: Actor
    active_tokens: int
    last_used_at: datetime | None


@dataclass(frozen=True)
class IssuedToken:
    token: ActorToken
    secret: str  # returned once, never stored


@dataclass(frozen=True)
class TokenIdentity:
    """Who a valid bearer token speaks for."""

    actor: Actor
    token: ActorToken
    user: User  # the responsible person; still a member of the workspace


def _active(now: datetime) -> ColumnElement[bool]:
    return and_(
        ActorToken.revoked_at.is_(None),
        or_(ActorToken.expires_at.is_(None), ActorToken.expires_at > now),
    )


async def list_actors(db: AsyncSession, workspace_id: uuid.UUID) -> list[ActorSummary]:
    now = _now()
    stats = (
        select(
            ActorToken.actor_id,
            func.count().filter(_active(now)).label("n"),
            # Last use across every token, so revoking the only used one keeps the history.
            func.max(ActorToken.last_used_at).label("used"),
        )
        .where(ActorToken.workspace_id == workspace_id)
        .group_by(ActorToken.actor_id)
        .subquery()
    )
    rows = await db.execute(
        select(Actor, stats.c.n, stats.c.used)
        .outerjoin(stats, stats.c.actor_id == Actor.id)
        .where(Actor.workspace_id == workspace_id)
        .order_by(Actor.name)
    )
    return [ActorSummary(a, n or 0, used) for a, n, used in rows]


async def get_actor(db: AsyncSession, workspace_id: uuid.UUID, actor_id: uuid.UUID) -> Actor:
    actor = await db.scalar(
        select(Actor).where(Actor.id == actor_id, Actor.workspace_id == workspace_id)
    )
    if actor is None:
        raise NotFoundError("Actor not found.")
    return actor


async def create_actor(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    *,
    by: User,
    kind: ActorKind,
    name: str,
    provider: str = "",
    description: str = "",
) -> Actor:
    actor = Actor(
        workspace_id=workspace_id,
        kind=kind.value,
        name=name,
        provider=provider,
        description=description,
        responsible_user_id=by.id,
    )
    db.add(actor)
    try:
        await db.flush()
    except IntegrityError as exc:
        await db.rollback()
        raise ConflictError("An actor with this name already exists.") from exc
    audit(db, workspace_id, by.id, "actor.created", "actor", actor.id, {"kind": kind.value})
    await db.commit()
    return actor


async def update_actor(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    actor_id: uuid.UUID,
    *,
    by: User,
    name: str | None = None,
    provider: str | None = None,
    description: str | None = None,
    disabled: bool | None = None,
) -> Actor:
    actor = await get_actor(db, workspace_id, actor_id)
    changed: list[str] = []
    if name is not None and name != actor.name:
        actor.name, changed = name, [*changed, "name"]
    if provider is not None and provider != actor.provider:
        actor.provider, changed = provider, [*changed, "provider"]
    if description is not None and description != actor.description:
        actor.description, changed = description, [*changed, "description"]
    if disabled is not None and disabled != (actor.disabled_at is not None):
        actor.disabled_at = _now() if disabled else None
        changed.append("disabled" if disabled else "enabled")
    if not changed:
        return actor
    try:
        await db.flush()
    except IntegrityError as exc:
        await db.rollback()
        raise ConflictError("An actor with this name already exists.") from exc
    audit(db, workspace_id, by.id, "actor.updated", "actor", actor.id, {"changed": changed})
    await db.commit()
    await db.refresh(actor)
    return actor


async def delete_actor(
    db: AsyncSession, workspace_id: uuid.UUID, actor_id: uuid.UUID, *, by: User
) -> None:
    actor = await get_actor(db, workspace_id, actor_id)
    audit(db, workspace_id, by.id, "actor.deleted", "actor", actor.id, {"name": actor.name})
    await db.delete(actor)  # its tokens go with it (ON DELETE CASCADE)
    await db.commit()


async def list_tokens(
    db: AsyncSession, workspace_id: uuid.UUID, actor_id: uuid.UUID
) -> list[ActorToken]:
    await get_actor(db, workspace_id, actor_id)
    rows = await db.scalars(
        select(ActorToken)
        .where(ActorToken.actor_id == actor_id, ActorToken.workspace_id == workspace_id)
        .order_by(ActorToken.created_at.desc())
    )
    return list(rows)


async def issue_token(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    actor_id: uuid.UUID,
    *,
    by: User,
    name: str,
    expires_in_days: int | None,
) -> IssuedToken:
    # Lock the actor row so concurrent requests cannot both pass the limit below.
    actor = await db.scalar(
        select(Actor)
        .where(Actor.id == actor_id, Actor.workspace_id == workspace_id)
        .with_for_update()
    )
    if actor is None:
        raise NotFoundError("Actor not found.")
    now = _now()
    active = await db.scalar(
        select(func.count())
        .select_from(ActorToken)
        .where(ActorToken.actor_id == actor.id, _active(now))
    )
    if (active or 0) >= MAX_TOKENS_PER_ACTOR:
        raise ConflictError(
            f"An actor can have at most {MAX_TOKENS_PER_ACTOR} active tokens. Revoke one first."
        )
    secret = new_token()
    token = ActorToken(
        actor_id=actor.id,
        workspace_id=workspace_id,
        name=name,
        token_hash=hash_token(secret),
        prefix=secret[:SHOWN_PREFIX_LENGTH],
        created_by=by.id,
        expires_at=now + timedelta(days=expires_in_days) if expires_in_days else None,
    )
    db.add(token)
    await db.flush()
    audit(db, workspace_id, by.id, "actor.token_created", "actor", actor.id, {"token": name})
    await db.commit()
    return IssuedToken(token, secret)


async def revoke_token(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    actor_id: uuid.UUID,
    token_id: uuid.UUID,
    *,
    by: User,
) -> None:
    token = await db.scalar(
        select(ActorToken).where(
            ActorToken.id == token_id,
            ActorToken.actor_id == actor_id,
            ActorToken.workspace_id == workspace_id,
        )
    )
    if token is None:
        raise NotFoundError("Token not found.")
    if token.revoked_at is None:
        token.revoked_at = _now()
        audit(
            db, workspace_id, by.id, "actor.token_revoked", "actor", actor_id, {"token": token.name}
        )
        await db.commit()


async def resolve_token(db: AsyncSession, secret: str) -> TokenIdentity | None:
    """The actor a bearer token belongs to, or None when the token is unknown, revoked or
    expired, the actor is disabled, or the responsible person has left the workspace."""
    if not secret.startswith(TOKEN_PREFIX) or len(secret) > 100:
        return None
    now = _now()
    row = (
        await db.execute(
            select(ActorToken, Actor, User)
            .join(Actor, Actor.id == ActorToken.actor_id)
            .join(User, User.id == Actor.responsible_user_id)
            .join(
                Membership,
                (Membership.workspace_id == Actor.workspace_id) & (Membership.user_id == User.id),
            )
            .where(
                ActorToken.token_hash == hash_token(secret),
                Actor.workspace_id == ActorToken.workspace_id,
                Actor.disabled_at.is_(None),
                User.is_active.is_(True),
                _active(now),
            )
        )
    ).first()
    if row is None:
        return None
    token, actor, user = row
    if token.last_used_at is None or now - token.last_used_at > TOUCH_INTERVAL:
        token.last_used_at = now
        await db.commit()
    return TokenIdentity(actor=actor, token=token, user=user)


async def grants(
    db: AsyncSession, workspace_id: uuid.UUID, actor_id: uuid.UUID
) -> dict[str, Grant]:
    """The Owner's explicit decisions for one actor, by capability name."""
    rows = await db.scalars(
        select(ActorGrant).where(
            ActorGrant.workspace_id == workspace_id, ActorGrant.actor_id == actor_id
        )
    )
    return {g.capability: cast(Grant, g.decision) for g in rows}


async def set_grant(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    actor_id: uuid.UUID,
    capability: str,
    decision: Grant | None,
    *,
    by: User,
) -> None:
    """Set or clear (None: back to the default for its effect) one grant."""
    actor = await get_actor(db, workspace_id, actor_id)
    # Lock the actor so two first-time writes of the same grant queue instead of colliding.
    await db.execute(select(Actor.id).where(Actor.id == actor.id).with_for_update())
    row = await db.get(ActorGrant, (actor.id, capability), populate_existing=True)
    if decision is None:
        if row is None:
            return
        await db.delete(row)
    elif row is None:
        db.add(ActorGrant(actor_id=actor.id, capability=capability, workspace_id=workspace_id,
                          decision=decision, updated_by=by.id))  # fmt: skip
    elif row.decision == decision:
        return
    else:
        row.decision, row.updated_by = decision, by.id
    audit(db, workspace_id, by.id, "actor.grant_set", "actor", actor.id,
          {"capability": capability, "decision": decision})  # fmt: skip
    await db.commit()
