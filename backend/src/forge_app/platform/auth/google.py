"""Sign in with Google: a small OpenID Connect client (authorization code flow with PKCE).

The browser only ever carries the authorization ``code`` and ``state``. The code is exchanged
server-side with the client secret, and the ID token that comes back is verified here: RS256
signature against Google's published keys, issuer, audience, expiry and the ``nonce`` this
server generated. See ADR 0030 for the threat model.

Endpoints are fixed constants (from Google's discovery document) rather than discovered at
runtime: one fewer network call per sign-in, and nothing an attacker could redirect.
"""

import base64
import hashlib
import logging
import secrets
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlencode

import httpx
import jwt

logger = logging.getLogger(__name__)

GOOGLE_AUTHORIZATION_ENDPOINT = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_ENDPOINT = "https://oauth2.googleapis.com/token"  # noqa: S105  # a URL
GOOGLE_JWKS_URI = "https://www.googleapis.com/oauth2/v3/certs"
# Google documents both spellings of its issuer.
GOOGLE_ISSUERS = ("https://accounts.google.com", "accounts.google.com")

HTTP_TIMEOUT_SECONDS = 10.0
# Allowed clock difference between this server and Google when checking exp and iat.
CLOCK_SKEW_SECONDS = 60
JWKS_CACHE_SECONDS = 3600
# An unknown key id triggers a refetch (Google rotates keys), but at most this often.
JWKS_MIN_REFETCH_SECONDS = 60


class GoogleAuthError(Exception):
    """A sign-in that must not proceed. ``code`` is safe to show in a URL; the detail is for
    logs and never contains tokens or emails."""

    def __init__(self, code: str, detail: str) -> None:
        super().__init__(detail)
        self.code = code


@dataclass(frozen=True)
class GoogleIdentity:
    subject: str  # Google's stable account id ("sub"): the only thing identities match on
    email: str | None
    email_verified: bool
    name: str | None


def new_state() -> str:
    return secrets.token_urlsafe(32)


def new_nonce() -> str:
    return secrets.token_urlsafe(32)


def new_code_verifier() -> str:
    """RFC 7636: 43 to 128 characters. 64 random bytes give 86."""
    return secrets.token_urlsafe(64)


def code_challenge(verifier: str) -> str:
    """The S256 challenge: base64url(SHA-256(verifier)) without padding."""
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


class GoogleOidcClient:
    def __init__(
        self,
        *,
        client_id: str,
        client_secret: str,
        redirect_uri: str,
        transport: httpx.AsyncBaseTransport | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.client_id = client_id
        self._client_secret = client_secret
        self.redirect_uri = redirect_uri
        self._transport = transport  # tests pass httpx.MockTransport; None means the network
        self._clock = clock
        self._keys: dict[str, jwt.PyJWK] = {}
        self._keys_fetched_at: float | None = None

    def authorization_url(self, *, state: str, nonce: str, challenge: str) -> str:
        params = {
            "client_id": self.client_id,
            "redirect_uri": self.redirect_uri,
            "response_type": "code",
            "scope": "openid email profile",
            "state": state,
            "nonce": nonce,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
            "prompt": "select_account",  # let people with several Google accounts choose
        }
        return f"{GOOGLE_AUTHORIZATION_ENDPOINT}?{urlencode(params)}"

    def _http(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(transport=self._transport, timeout=HTTP_TIMEOUT_SECONDS)

    async def exchange_code(self, *, code: str, code_verifier: str) -> str:
        """Trade the authorization code for tokens; return the raw ID token."""
        form = {
            "code": code,
            "client_id": self.client_id,
            "client_secret": self._client_secret,
            "redirect_uri": self.redirect_uri,
            "grant_type": "authorization_code",
            "code_verifier": code_verifier,
        }
        try:
            async with self._http() as http:
                response = await http.post(GOOGLE_TOKEN_ENDPOINT, data=form)
        except httpx.HTTPError as exc:
            raise GoogleAuthError("google_unavailable", f"token endpoint: {type(exc)}") from exc
        if response.status_code != 200:
            # The body may echo request details; log only the status.
            raise GoogleAuthError("google_failed", f"token endpoint HTTP {response.status_code}")
        try:
            id_token = response.json().get("id_token")
        except ValueError as exc:
            raise GoogleAuthError("google_failed", "token response is not JSON") from exc
        if not isinstance(id_token, str) or not id_token:
            raise GoogleAuthError("google_failed", "token response has no id_token")
        return id_token

    async def _fetch_keys(self) -> None:
        try:
            async with self._http() as http:
                response = await http.get(GOOGLE_JWKS_URI)
            response.raise_for_status()
            key_set = jwt.PyJWKSet.from_dict(response.json())
        except (httpx.HTTPError, ValueError, jwt.PyJWKSetError) as exc:
            raise GoogleAuthError("google_unavailable", f"JWKS: {type(exc)}") from exc
        self._keys = {key.key_id: key for key in key_set.keys if key.key_id}
        self._keys_fetched_at = self._clock()

    async def _signing_key(self, kid: str) -> jwt.PyJWK:
        now = self._clock()
        fetched = self._keys_fetched_at
        stale = fetched is None or now - fetched > JWKS_CACHE_SECONDS
        rotated = fetched is not None and now - fetched > JWKS_MIN_REFETCH_SECONDS
        if stale or (kid not in self._keys and rotated):
            await self._fetch_keys()
        key = self._keys.get(kid)
        if key is None:
            raise GoogleAuthError("google_failed", "ID token signed with an unknown key")
        return key

    async def verify_id_token(self, id_token: str, *, nonce: str) -> GoogleIdentity:
        try:
            header = jwt.get_unverified_header(id_token)
        except jwt.InvalidTokenError as exc:
            raise GoogleAuthError("google_failed", "ID token is malformed") from exc
        # Pin the algorithm: never trust the token's own "alg" (no "none", no HS256 key confusion).
        if header.get("alg") != "RS256" or not isinstance(header.get("kid"), str):
            raise GoogleAuthError("google_failed", "ID token has an unexpected header")
        key = await self._signing_key(header["kid"])
        try:
            claims: dict[str, Any] = jwt.decode(
                id_token,
                key=key.key,
                algorithms=["RS256"],
                audience=self.client_id,
                issuer=GOOGLE_ISSUERS,
                leeway=CLOCK_SKEW_SECONDS,
                options={"require": ["exp", "iat", "iss", "aud", "sub", "nonce"]},
            )
        except jwt.InvalidTokenError as exc:
            raise GoogleAuthError("google_failed", f"ID token rejected: {type(exc)}") from exc
        if not secrets.compare_digest(str(claims["nonce"]), nonce):
            raise GoogleAuthError("google_failed", "ID token nonce does not match")
        azp = claims.get("azp")
        if azp is not None and azp != self.client_id:
            raise GoogleAuthError("google_failed", "ID token was issued to another client")
        subject = claims["sub"]
        if not isinstance(subject, str) or not subject or len(subject) > 255:
            raise GoogleAuthError("google_failed", "ID token has an invalid subject")
        email = claims.get("email")
        name = claims.get("name")
        return GoogleIdentity(
            subject=subject,
            email=email if isinstance(email, str) else None,
            # Google sends a boolean; be strict rather than treat "false" as truthy.
            email_verified=claims.get("email_verified") is True,
            name=name if isinstance(name, str) else None,
        )
