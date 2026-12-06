"""The Google OpenID Connect client against a fake Google: every ID token check must hold."""

import base64
import time
from urllib.parse import parse_qs, urlsplit

import httpx
import jwt
import pytest

from forge_app.platform.auth.google import (
    GOOGLE_AUTHORIZATION_ENDPOINT,
    GoogleAuthError,
    GoogleOidcClient,
    code_challenge,
    new_code_verifier,
)
from forge_app.platform.auth.router import safe_next_path
from forge_app.settings import Settings
from tests.fake_google import CLIENT_ID, CLIENT_SECRET, REDIRECT_URI, FakeGoogle, new_rsa_key

pytestmark = pytest.mark.anyio

NONCE = "nonce-123"


async def verify(fake: FakeGoogle, token: str | None = None, nonce: str = NONCE) -> object:
    return await fake.client().verify_id_token(token or fake.id_token(NONCE), nonce=nonce)


def test_code_challenge_is_rfc7636_s256() -> None:
    # The example from RFC 7636, appendix B.
    verifier = "dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk"
    assert code_challenge(verifier) == "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM"


def test_code_verifier_has_rfc_length_and_alphabet() -> None:
    verifier = new_code_verifier()
    assert 43 <= len(verifier) <= 128
    assert set(verifier) <= set("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_")
    assert new_code_verifier() != verifier


def test_authorization_url_carries_pkce_state_nonce_and_scopes() -> None:
    url = FakeGoogle().client().authorization_url(state="s1", nonce="n1", challenge="c1")
    parts = urlsplit(url)
    assert f"{parts.scheme}://{parts.netloc}{parts.path}" == GOOGLE_AUTHORIZATION_ENDPOINT
    query = {k: v[0] for k, v in parse_qs(parts.query).items()}
    assert query == {
        "client_id": CLIENT_ID,
        "redirect_uri": REDIRECT_URI,
        "response_type": "code",
        "scope": "openid email profile",
        "state": "s1",
        "nonce": "n1",
        "code_challenge": "c1",
        "code_challenge_method": "S256",
        "prompt": "select_account",
    }
    assert CLIENT_SECRET not in url


async def test_a_valid_token_yields_the_identity() -> None:
    identity = await verify(FakeGoogle())
    assert identity == type(identity)(  # type: ignore[call-arg]
        subject="google-sub-1", email="grace@gmail.com", email_verified=True, name="Grace Hopper"
    )


async def test_the_short_issuer_spelling_is_accepted() -> None:
    fake = FakeGoogle(overrides={"iss": "accounts.google.com"})
    assert (await verify(fake)).subject == "google-sub-1"  # type: ignore[attr-defined]


@pytest.mark.parametrize(
    "overrides",
    [
        {"aud": "someone-else.apps.googleusercontent.com"},
        {"iss": "https://evil.example.com"},
        {"exp": int(time.time()) - 3600},
        {"iat": int(time.time()) + 3600},
        {"azp": "another-client"},
        {"sub": ""},
        {"nonce": None},  # removed
    ],
    ids=["audience", "issuer", "expired", "issued-in-future", "azp", "empty-sub", "no-nonce"],
)
async def test_tokens_failing_a_claim_check_are_refused(overrides: dict[str, object]) -> None:
    with pytest.raises(GoogleAuthError) as caught:
        await verify(FakeGoogle(overrides=overrides))
    assert caught.value.code == "google_failed"


async def test_a_token_for_another_sign_in_is_refused_by_nonce() -> None:
    with pytest.raises(GoogleAuthError):
        await verify(FakeGoogle(), nonce="the-nonce-this-browser-was-given")


async def test_a_token_signed_by_another_key_is_refused() -> None:
    fake = FakeGoogle()
    forger = FakeGoogle(key=new_rsa_key())  # same kid, different key
    with pytest.raises(GoogleAuthError):
        await verify(fake, token=forger.id_token(NONCE))


async def test_alg_none_and_hs256_are_refused() -> None:
    fake = FakeGoogle()
    claims = jwt.decode(fake.id_token(NONCE), options={"verify_signature": False})
    unsigned = jwt.encode(claims, key=None, algorithm="none", headers={"kid": fake.kid})
    # HS256 "signed" with the public key: the classic algorithm-confusion attack.
    public_pem = fake.jwks()["keys"][0]["n"].encode()
    confused = jwt.encode(claims, public_pem, algorithm="HS256", headers={"kid": fake.kid})
    for token in (unsigned, confused):
        with pytest.raises(GoogleAuthError):
            await verify(fake, token=token)


async def test_a_tampered_payload_is_refused() -> None:
    fake = FakeGoogle()
    header, _payload, signature = fake.id_token(NONCE).split(".")
    claims = jwt.decode(fake.id_token(NONCE), options={"verify_signature": False})
    claims["sub"] = "victim"
    forged = base64.urlsafe_b64encode(jwt.api_jws.json.dumps(claims).encode()).rstrip(b"=")
    with pytest.raises(GoogleAuthError):
        await verify(fake, token=f"{header}.{forged.decode()}.{signature}")


async def test_garbage_is_refused() -> None:
    with pytest.raises(GoogleAuthError):
        await verify(FakeGoogle(), token="not-a-jwt")


async def test_email_verified_must_be_a_real_true() -> None:
    identity = await verify(FakeGoogle(email_verified="true"))
    assert identity.email_verified is False  # type: ignore[attr-defined]


async def test_keys_are_cached_and_refetched_when_google_rotates() -> None:
    fake = FakeGoogle()
    now = [1000.0]
    client = GoogleOidcClient(
        client_id=CLIENT_ID,
        client_secret=CLIENT_SECRET,
        redirect_uri=REDIRECT_URI,
        transport=httpx.MockTransport(fake.handler),
        clock=lambda: now[0],
    )
    await client.verify_id_token(fake.id_token(NONCE), nonce=NONCE)
    await client.verify_id_token(fake.id_token(NONCE), nonce=NONCE)
    assert fake.jwks_requests == 1

    fake.key, fake.kid = new_rsa_key(), "test-key-2"  # Google rotates its signing key
    # An unknown kid right after a fetch does not hammer Google...
    with pytest.raises(GoogleAuthError):
        await client.verify_id_token(fake.id_token(NONCE), nonce=NONCE)
    assert fake.jwks_requests == 1
    # ...but a minute later the new key is fetched and accepted.
    now[0] += 61
    await client.verify_id_token(fake.id_token(NONCE), nonce=NONCE)
    assert fake.jwks_requests == 2


async def test_unreachable_keys_are_reported_as_unavailable() -> None:
    with pytest.raises(GoogleAuthError) as caught:
        await verify(FakeGoogle(jwks_status=503))
    assert caught.value.code == "google_unavailable"


async def test_code_exchange_sends_secret_verifier_and_redirect_uri() -> None:
    fake = FakeGoogle(nonce=NONCE)
    verifier = new_code_verifier()
    fake.expected_challenge = code_challenge(verifier)

    token = await fake.client().exchange_code(code="auth-code", code_verifier=verifier)

    assert token.count(".") == 2
    assert fake.token_requests == [
        {
            "code": "auth-code",
            "client_id": CLIENT_ID,
            "client_secret": CLIENT_SECRET,
            "redirect_uri": REDIRECT_URI,
            "grant_type": "authorization_code",
            "code_verifier": verifier,
        }
    ]


async def test_code_exchange_failures_are_reported() -> None:
    with pytest.raises(GoogleAuthError) as caught:
        await FakeGoogle(token_status=400).client().exchange_code(code="c", code_verifier="v")
    assert caught.value.code == "google_failed"
    with pytest.raises(GoogleAuthError):
        await (
            FakeGoogle(token_body={"access_token": "x"})
            .client()
            .exchange_code(code="c", code_verifier="v")
        )

    def boom(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("down", request=request)

    client = GoogleOidcClient(
        client_id=CLIENT_ID,
        client_secret=CLIENT_SECRET,
        redirect_uri=REDIRECT_URI,
        transport=httpx.MockTransport(boom),
    )
    with pytest.raises(GoogleAuthError) as caught:
        await client.exchange_code(code="c", code_verifier="v")
    assert caught.value.code == "google_unavailable"


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (None, "/"),
        ("", "/"),
        ("/w/abc/projects", "/w/abc/projects"),
        ("/learn?tab=missions", "/learn?tab=missions"),
        ("https://evil.example.com", "/"),
        ("//evil.example.com", "/"),
        ("/\\evil.example.com", "/"),
        ("/ok\\..\\x", "/"),
        ("/a\r\nSet-Cookie: x=1", "/"),
        ("relative/path", "/"),
        ("/" + "a" * 600, "/"),
    ],
)
def test_next_path_allows_only_same_site_paths(value: str | None, expected: str) -> None:
    assert safe_next_path(value) == expected


def base_settings(**values: object) -> Settings:
    return Settings(database_url="postgresql+asyncpg://u:p@h/db", **values)  # type: ignore[arg-type]


def test_google_is_enabled_only_when_fully_configured() -> None:
    assert not base_settings().google_enabled
    assert not base_settings(google_client_id="id", google_client_secret="s").google_enabled
    full = base_settings(
        google_client_id="id", google_client_secret="s", public_base_url="https://forge.example/"
    )
    assert full.google_enabled
    assert full.google_redirect_uri == "https://forge.example/api/v1/auth/google/callback"


def test_public_base_url_must_be_http() -> None:
    with pytest.raises(ValueError, match="PUBLIC_BASE_URL"):
        base_settings(public_base_url="javascript:alert(1)")


def test_settings_refuse_an_install_nobody_can_sign_in_to() -> None:
    with pytest.raises(ValueError, match="No sign-in method"):
        base_settings(password_auth_enabled=False)
    assert base_settings(password_auth_enabled=False, local_mode=True).local_mode


def test_client_secret_is_not_in_settings_repr() -> None:
    settings = base_settings(google_client_id="id", google_client_secret="very-secret-value")
    assert "very-secret-value" not in repr(settings)
