"""Auth use cases: register, log in, resolve a session, log out."""

import logging
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from forge_app.platform.auth import repository
from forge_app.platform.auth.models import Session, User
from forge_app.platform.auth.security import (
    hash_password,
    hash_token,
    needs_rehash,
    new_session_token,
    normalise_email,
    verify_password,
)
from forge_app.platform.errors import AppError, ConflictError
from forge_app.platform.workspaces import service as workspaces

logger = logging.getLogger(__name__)

# Writing last_seen_at on every request would turn every read into a write.
TOUCH_INTERVAL = timedelta(minutes=15)


class InvalidCredentialsError(AppError):
    status_code = 401
    code = "invalid_credentials"


@dataclass(frozen=True)
class IssuedSession:
    user: User
    token: str  # the raw token: goes in the cookie, never stored or logged
    expires_at: datetime


def _now() -> datetime:
    return datetime.now(UTC)


async def _issue_session(
    db: AsyncSession, user: User, ttl: timedelta, user_agent: str | None
) -> IssuedSession:
    token = new_session_token()
    now = _now()
    session = Session(
        user_id=user.id,
        token_hash=hash_token(token),
        expires_at=now + ttl,
        last_seen_at=now,
        user_agent=(user_agent or "")[:256] or None,
    )
    db.add(session)
    return IssuedSession(user=user, token=token, expires_at=session.expires_at)


async def register(
    db: AsyncSession,
    *,
    email: str,
    password: str,
    display_name: str,
    ttl: timedelta,
    user_agent: str | None,
) -> IssuedSession:
    user = User(
        email=normalise_email(email),
        password_hash=hash_password(password),
        display_name=display_name,
    )
    db.add(user)
    try:
        await db.flush()
    except IntegrityError as exc:
        await db.rollback()
        raise ConflictError("An account with this email already exists.") from exc
    # Every account starts with a personal workspace (MVP ADR-003: a solo user is a team of one).
    await workspaces.create_workspace(
        db, owner=user, name=workspaces.personal_workspace_name(display_name)
    )
    issued = await _issue_session(db, user, ttl, user_agent)
    await db.commit()
    logger.info("user_registered", extra={"user_id": str(user.id)})
    return issued


async def login(
    db: AsyncSession, *, email: str, password: str, ttl: timedelta, user_agent: str | None
) -> IssuedSession:
    user = await repository.get_user_by_email(db, normalise_email(email))
    if not verify_password(user.password_hash if user else None, password):
        raise InvalidCredentialsError("Email or password is incorrect.")
    assert user is not None  # noqa: S101  # verify_password returns False for a missing user
    if not user.is_active:
        raise InvalidCredentialsError("Email or password is incorrect.")
    if needs_rehash(user.password_hash):
        user.password_hash = hash_password(password)
    await repository.delete_expired_sessions(db, _now())
    issued = await _issue_session(db, user, ttl, user_agent)
    await db.commit()
    logger.info("user_logged_in", extra={"user_id": str(user.id)})
    return issued


async def resolve_session(db: AsyncSession, token: str) -> User | None:
    now = _now()
    found = await repository.get_session_with_user(db, hash_token(token), now)
    if found is None:
        return None
    session, user = found
    if now - session.last_seen_at > TOUCH_INTERVAL:
        await repository.touch_session(db, session.id, now)
        await db.commit()
    return user


async def logout(db: AsyncSession, token: str) -> None:
    await repository.delete_session(db, hash_token(token))
    await db.commit()
