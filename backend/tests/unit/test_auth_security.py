import pytest

from forge_app.platform.auth.security import (
    hash_password,
    hash_token,
    new_session_token,
    normalise_email,
    verify_password,
)
from forge_app.platform.ratelimit import RateLimitedError, RateLimiter


def test_password_round_trip() -> None:
    hashed = hash_password("a long enough password")

    assert verify_password(hashed, "a long enough password")
    assert not verify_password(hashed, "a different password")


def test_unknown_user_never_verifies() -> None:
    assert not verify_password(None, "anything at all")


def test_same_password_hashes_differently_each_time() -> None:
    assert hash_password("same password here") != hash_password("same password here")


def test_tokens_are_long_unique_and_hashed_deterministically() -> None:
    first, second = new_session_token(), new_session_token()

    assert first != second
    assert len(first) >= 43  # 32 random bytes, base64url
    assert hash_token(first) == hash_token(first)
    assert len(hash_token(first)) == 32


def test_email_normalisation() -> None:
    assert normalise_email("  Alice@Example.COM ") == "alice@example.com"


def test_rate_limiter_allows_the_limit_then_blocks_until_the_window_passes() -> None:
    now = [0.0]
    limiter = RateLimiter(limit=2, window_seconds=60, clock=lambda: now[0])

    limiter.hit("k")
    limiter.hit("k")
    with pytest.raises(RateLimitedError) as blocked:
        limiter.hit("k")
    assert blocked.value.retry_after_seconds == 60

    now[0] = 61.0
    limiter.hit("k")  # window passed: allowed again


def test_rate_limiter_counts_keys_separately() -> None:
    limiter = RateLimiter(limit=1, window_seconds=60, clock=lambda: 0.0)

    limiter.hit("a")
    limiter.hit("b")
