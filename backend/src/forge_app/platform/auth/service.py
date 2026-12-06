"""Auth use cases: register, log in, sign in with Google, local mode, sessions, log out."""

import logging
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from forge_app.platform.auth import repository
from forge_app.platform.auth.google import (
    GoogleAuthError,
    GoogleIdentity,
    code_challenge,
    new_code_verifier,
    new_nonce,
    new_state,
)
from forge_app.platform.auth.models import OAuthState, Session, User, UserIdentity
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

GOOGLE = "google"
# How long a user may spend on Google's consent screen before the sign-in must restart.
OAUTH_STATE_TTL = timedelta(minutes=10)
LOCAL_OWNER_EMAIL = "owner@forge.local"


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
    # verify_password returns False for a missing user and for an account without a password.
    assert user is not None and user.password_hash is not None  # noqa: S101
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


# ---------- Sign in with Google (ADR 0030) ----------


@dataclass(frozen=True)
class PendingSignIn:
    state: str  # raw value: goes in the binding cookie and the authorization URL, never stored
    nonce: str
    challenge: str


async def start_google(
    db: AsyncSession, *, next_path: str, link_user_id: uuid.UUID | None
) -> PendingSignIn:
    """Record a pending sign-in and return what the authorization URL needs."""
    state, nonce, verifier = new_state(), new_nonce(), new_code_verifier()
    now = _now()
    await repository.delete_expired_oauth_states(db, now)
    db.add(
        OAuthState(
            state_hash=hash_token(state),
            provider=GOOGLE,
            nonce=nonce,
            code_verifier=verifier,
            next_path=next_path,
            link_user_id=link_user_id,
            expires_at=now + OAUTH_STATE_TTL,
        )
    )
    await db.commit()
    return PendingSignIn(state=state, nonce=nonce, challenge=code_challenge(verifier))


async def consume_google_state(db: AsyncSession, state: str) -> OAuthState:
    """Look up a pending sign-in and delete it, so a state can be used once only."""
    row = await repository.get_oauth_state(db, hash_token(state))
    if row is None:
        raise GoogleAuthError("google_state", "unknown or already used state")
    await repository.delete_oauth_state(db, row.id)
    await db.commit()
    if row.expires_at <= _now() or row.provider != GOOGLE:
        raise GoogleAuthError("google_state", "expired state")
    return row


def _display_name(identity: GoogleIdentity, email: str) -> str:
    name = (identity.name or "").strip() or email.split("@", 1)[0]
    return name[:100]


async def sign_in_with_google(
    db: AsyncSession, identity: GoogleIdentity, *, ttl: timedelta, user_agent: str | None
) -> IssuedSession:
    """Sign in the user linked to this Google account, or create one.

    Never links to an existing account by email alone: FORGE does not verify the email of a
    password account, so whoever registered it may not own the address. Linking an existing
    account is an explicit step for its signed-in owner (``link_google``).
    """
    now = _now()
    linked = await repository.get_identity(db, GOOGLE, identity.subject)
    if linked is not None:
        user = await repository.get_user(db, linked.user_id)
        if user is None or not user.is_active:
            raise GoogleAuthError("account_disabled", "linked user is inactive")
        linked.last_login_at = now
        linked.email = identity.email
        await repository.delete_expired_sessions(db, now)
        issued = await _issue_session(db, user, ttl, user_agent)
        await db.commit()
        logger.info("user_logged_in", extra={"user_id": str(user.id), "method": GOOGLE})
        return issued

    if not identity.email or not identity.email_verified:
        raise GoogleAuthError("google_email_unverified", "Google account email is not verified")
    email = normalise_email(identity.email)
    if await repository.get_user_by_email(db, email) is not None:
        raise GoogleAuthError("google_account_exists", "an account already uses this email")
    user = User(email=email, password_hash=None, display_name=_display_name(identity, email))
    db.add(user)
    try:
        await db.flush()
        db.add(
            UserIdentity(
                user_id=user.id,
                provider=GOOGLE,
                subject=identity.subject,
                email=identity.email,
                last_login_at=now,
            )
        )
        await db.flush()
    except IntegrityError as exc:  # a concurrent sign-in or registration won the race
        await db.rollback()
        raise GoogleAuthError("google_account_exists", "account created concurrently") from exc
    await workspaces.create_workspace(
        db, owner=user, name=workspaces.personal_workspace_name(user.display_name)
    )
    issued = await _issue_session(db, user, ttl, user_agent)
    await db.commit()
    logger.info("user_registered", extra={"user_id": str(user.id), "method": GOOGLE})
    return issued


async def link_google(db: AsyncSession, user_id: uuid.UUID, identity: GoogleIdentity) -> None:
    """Connect a Google account to the signed-in user who started the flow."""
    user = await repository.get_user(db, user_id)
    if user is None or not user.is_active:
        raise GoogleAuthError("account_disabled", "user is inactive")
    existing = await repository.get_identity(db, GOOGLE, identity.subject)
    if existing is not None:
        if existing.user_id == user_id:
            return  # already connected: nothing to do
        raise GoogleAuthError("google_already_linked", "Google account linked to another user")
    if await repository.get_identity_for_user(db, user_id, GOOGLE) is not None:
        raise GoogleAuthError("google_other_linked", "user already has another Google account")
    db.add(
        UserIdentity(
            user_id=user_id, provider=GOOGLE, subject=identity.subject, email=identity.email
        )
    )
    try:
        await db.flush()
    except IntegrityError as exc:
        await db.rollback()
        raise GoogleAuthError("google_already_linked", "linked concurrently") from exc
    await db.commit()
    logger.info("identity_linked", extra={"user_id": str(user_id), "method": GOOGLE})


# ---------- Single-user local mode (ADR 0030) ----------


async def sign_in_local_owner(
    db: AsyncSession, *, owner_name: str, ttl: timedelta, user_agent: str | None
) -> IssuedSession:
    """Sign in the install's owner: the earliest active account, created on first use."""
    user = await repository.get_first_active_user(db)
    if user is None:
        user = User(email=LOCAL_OWNER_EMAIL, password_hash=None, display_name=owner_name)
        db.add(user)
        await db.flush()
        await workspaces.create_workspace(
            db, owner=user, name=workspaces.personal_workspace_name(owner_name)
        )
        logger.info("user_registered", extra={"user_id": str(user.id), "method": "local"})
    now = _now()
    await repository.delete_expired_sessions(db, now)
    issued = await _issue_session(db, user, ttl, user_agent)
    await db.commit()
    logger.info("user_logged_in", extra={"user_id": str(user.id), "method": "local"})
    return issued
