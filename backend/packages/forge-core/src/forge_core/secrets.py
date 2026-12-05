"""Encrypt secrets at rest (provider API keys) with AES-256-GCM.

The key comes from the host (an environment variable), never from the database. Stored values
look like ``v1:<key id>:<base64 nonce + ciphertext>``; the key id lets keys be rotated: list the
new key first and keep old ones until every value has been re-encrypted. The workspace id is
bound as associated data, so a ciphertext copied into another workspace's row won't decrypt.
"""

import base64
import binascii
import hashlib
import os
from collections.abc import Sequence
from dataclasses import dataclass

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

PREFIX = "v1"
NONCE_BYTES = 12


class SecretsError(Exception):
    """Encryption isn't configured, or a stored value can't be decrypted."""


def generate_key() -> str:
    """A new random key, in the format the environment variable expects."""
    return base64.urlsafe_b64encode(os.urandom(32)).decode()


def _key_id(key: bytes) -> str:
    return hashlib.sha256(key).hexdigest()[:8]


@dataclass(frozen=True)
class SecretBox:
    keys: tuple[bytes, ...]

    @classmethod
    def from_config(cls, value: str | None) -> "SecretBox | None":
        """Comma-separated urlsafe-base64 32-byte keys, newest first. None if not configured."""
        if not value or not value.strip():
            return None
        keys = []
        for part in value.split(","):
            try:
                key = base64.urlsafe_b64decode(part.strip())
            except (binascii.Error, ValueError):
                raise SecretsError("The encryption key isn't valid base64.") from None
            if len(key) != 32:
                raise SecretsError("Each encryption key must be 32 bytes (base64 encoded).")
            keys.append(key)
        return cls(tuple(keys))

    def encrypt(self, plaintext: str, *, context: str) -> str:
        key = self.keys[0]
        nonce = os.urandom(NONCE_BYTES)
        sealed = AESGCM(key).encrypt(nonce, plaintext.encode(), context.encode())
        body = base64.urlsafe_b64encode(nonce + sealed).decode()
        return f"{PREFIX}:{_key_id(key)}:{body}"

    def decrypt(self, stored: str, *, context: str) -> str:
        try:
            prefix, key_id, body = stored.split(":", 2)
            raw = base64.urlsafe_b64decode(body)
        except (ValueError, binascii.Error):
            raise SecretsError("The stored secret is malformed.") from None
        if prefix != PREFIX:
            raise SecretsError("Unknown secret format.")
        candidates: Sequence[bytes] = [k for k in self.keys if _key_id(k) == key_id]
        if not candidates:
            raise SecretsError("The key that encrypted this secret isn't configured any more.")
        try:
            plain = AESGCM(candidates[0]).decrypt(
                raw[:NONCE_BYTES], raw[NONCE_BYTES:], context.encode()
            )
        except InvalidTag:
            raise SecretsError("The stored secret couldn't be decrypted.") from None
        return plain.decode()

    def needs_rotation(self, stored: str) -> bool:
        return not stored.startswith(f"{PREFIX}:{_key_id(self.keys[0])}:")


def hint(secret: str) -> str:
    """What the UI may show of a key: its last four characters."""
    tail = secret.strip()[-4:]
    return f"…{tail}" if len(secret.strip()) > 8 else "…"
