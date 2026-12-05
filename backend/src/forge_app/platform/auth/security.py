"""Password hashing and session tokens. Pure functions, no database."""

import hashlib
import secrets

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

# argon2-cffi's defaults follow RFC 9106's recommended profile (Argon2id).
_hasher = PasswordHasher()

# A real hash of a random password, verified when the email is unknown so that a login for a
# missing user takes as long as one with a wrong password (no user enumeration by timing).
_DUMMY_HASH = _hasher.hash(secrets.token_urlsafe(16))

PASSWORD_MIN_LENGTH = 12
# Argon2 cost grows with input; cap length so a huge "password" cannot be used for DoS.
PASSWORD_MAX_LENGTH = 128


def normalise_email(email: str) -> str:
    return email.strip().lower()


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password_hash: str | None, password: str) -> bool:
    """Constant-effort check. Pass ``None`` for an unknown user."""
    try:
        return _hasher.verify(password_hash or _DUMMY_HASH, password) and password_hash is not None
    except (VerificationError, InvalidHashError):
        return False


def needs_rehash(password_hash: str) -> bool:
    """True when hashing parameters were raised since this hash was made."""
    return _hasher.check_needs_rehash(password_hash)


def new_session_token() -> str:
    """256 bits from the OS CSPRNG, URL-safe for a cookie value."""
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> bytes:
    return hashlib.sha256(token.encode()).digest()
