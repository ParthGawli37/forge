"""Data access for users and sessions. No business rules here."""

import uuid
from datetime import datetime

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from forge_app.platform.auth.models import OAuthState, Session, User, UserIdentity


async def get_user_by_email(db: AsyncSession, email: str) -> User | None:
    return await db.scalar(select(User).where(User.email == email))


async def get_user(db: AsyncSession, user_id: uuid.UUID) -> User | None:
    return await db.get(User, user_id)


async def get_session_with_user(
    db: AsyncSession, token_hash: bytes, now: datetime
) -> tuple[Session, User] | None:
    row = (
        await db.execute(
            select(Session, User)
            .join(User, User.id == Session.user_id)
            .where(Session.token_hash == token_hash, Session.expires_at > now, User.is_active)
        )
    ).first()
    return None if row is None else (row[0], row[1])


async def touch_session(db: AsyncSession, session_id: uuid.UUID, now: datetime) -> None:
    await db.execute(update(Session).where(Session.id == session_id).values(last_seen_at=now))


async def delete_session(db: AsyncSession, token_hash: bytes) -> None:
    await db.execute(delete(Session).where(Session.token_hash == token_hash))


async def delete_expired_sessions(db: AsyncSession, now: datetime) -> None:
    await db.execute(delete(Session).where(Session.expires_at <= now))


async def get_identity(db: AsyncSession, provider: str, subject: str) -> UserIdentity | None:
    return await db.scalar(
        select(UserIdentity).where(
            UserIdentity.provider == provider, UserIdentity.subject == subject
        )
    )


async def get_identity_for_user(
    db: AsyncSession, user_id: uuid.UUID, provider: str
) -> UserIdentity | None:
    return await db.scalar(
        select(UserIdentity).where(
            UserIdentity.user_id == user_id, UserIdentity.provider == provider
        )
    )


async def list_identity_providers(db: AsyncSession, user_id: uuid.UUID) -> list[str]:
    rows = await db.scalars(
        select(UserIdentity.provider).where(UserIdentity.user_id == user_id).order_by("provider")
    )
    return list(rows)


async def get_oauth_state(db: AsyncSession, state_hash: bytes) -> OAuthState | None:
    return await db.scalar(select(OAuthState).where(OAuthState.state_hash == state_hash))


async def delete_oauth_state(db: AsyncSession, state_id: uuid.UUID) -> None:
    await db.execute(delete(OAuthState).where(OAuthState.id == state_id))


async def delete_expired_oauth_states(db: AsyncSession, now: datetime) -> None:
    await db.execute(delete(OAuthState).where(OAuthState.expires_at <= now))


async def get_first_active_user(db: AsyncSession) -> User | None:
    """The earliest active account: the owner of a single-user local install."""
    return await db.scalar(
        select(User).where(User.is_active).order_by(User.created_at, User.id).limit(1)
    )
