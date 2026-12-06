"""A stand-in for Google's token and key endpoints, served through httpx.MockTransport.

Tests never reach the network. The fake signs ID tokens with its own RSA key and publishes the
matching public key at the JWKS address, exactly as Google does, so the real verification code
runs end to end. Tests choose the claims of the next token and can break any part of it.
"""

import time
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import parse_qs

import httpx
import jwt
from cryptography.hazmat.primitives.asymmetric import rsa

from forge_app.platform.auth.google import (
    GOOGLE_JWKS_URI,
    GOOGLE_TOKEN_ENDPOINT,
    GoogleOidcClient,
    code_challenge,
)

CLIENT_ID = "test-client.apps.googleusercontent.com"
CLIENT_SECRET = "test-client-secret"  # fake: these tests never reach Google
REDIRECT_URI = "http://test/api/v1/auth/google/callback"
KID = "test-key-1"


def new_rsa_key() -> rsa.RSAPrivateKey:
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


@dataclass
class FakeGoogle:
    key: rsa.RSAPrivateKey = field(default_factory=new_rsa_key)
    kid: str = KID
    # Claims for the next ID token; "nonce" is filled from the authorization request.
    subject: str = "google-sub-1"
    email: str | None = "grace@gmail.com"
    email_verified: Any = True
    name: str | None = "Grace Hopper"
    overrides: dict[str, Any] = field(default_factory=dict)
    header_overrides: dict[str, Any] = field(default_factory=dict)
    token_status: int = 200
    token_body: dict[str, Any] | None = None  # replaces the whole token response when set
    jwks_status: int = 200
    # Filled in by the test from the authorization URL, so the token carries the right nonce.
    nonce: str | None = None
    # Each code the fake hands out maps to the PKCE verifier challenge it expects.
    expected_challenge: str | None = None
    token_requests: list[dict[str, str]] = field(default_factory=list)
    jwks_requests: int = 0

    def id_token(self, nonce: str | None = None) -> str:
        now = int(time.time())
        claims: dict[str, Any] = {
            "iss": "https://accounts.google.com",
            "aud": CLIENT_ID,
            "azp": CLIENT_ID,
            "sub": self.subject,
            "iat": now,
            "exp": now + 3600,
            "nonce": nonce if nonce is not None else self.nonce,
        }
        if self.email is not None:
            claims["email"] = self.email
            claims["email_verified"] = self.email_verified
        if self.name is not None:
            claims["name"] = self.name
        claims.update(self.overrides)
        claims = {k: v for k, v in claims.items() if v is not None}
        headers = {"kid": self.kid, **self.header_overrides}
        return jwt.encode(claims, self.key, algorithm="RS256", headers=headers)

    def jwks(self) -> dict[str, Any]:
        public = jwt.algorithms.RSAAlgorithm.to_jwk(self.key.public_key(), as_dict=True)
        return {"keys": [{**public, "kid": self.kid, "alg": "RS256", "use": "sig"}]}

    def handler(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url).split("?", 1)[0]
        if url == GOOGLE_TOKEN_ENDPOINT and request.method == "POST":
            form = {k: v[0] for k, v in parse_qs(request.content.decode()).items()}
            self.token_requests.append(form)
            if self.token_status != 200:
                return httpx.Response(self.token_status, json={"error": "invalid_grant"})
            if self.expected_challenge is not None and (
                code_challenge(form.get("code_verifier", "")) != self.expected_challenge
            ):
                return httpx.Response(400, json={"error": "invalid_grant"})
            body = self.token_body or {"access_token": "at", "id_token": self.id_token()}
            return httpx.Response(200, json=body)
        if url == GOOGLE_JWKS_URI and request.method == "GET":
            self.jwks_requests += 1
            if self.jwks_status != 200:
                return httpx.Response(self.jwks_status)
            return httpx.Response(200, json=self.jwks())
        return httpx.Response(404)

    def client(self, redirect_uri: str = REDIRECT_URI) -> GoogleOidcClient:
        return GoogleOidcClient(
            client_id=CLIENT_ID,
            client_secret=CLIENT_SECRET,
            redirect_uri=redirect_uri,
            transport=httpx.MockTransport(self.handler),
        )
