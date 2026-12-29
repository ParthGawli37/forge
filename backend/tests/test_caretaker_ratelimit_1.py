import pytest
from forge_app.platform.ratelimit import RateLimiter, RateLimitedError

def test_zero_limit_raises_rate_limited_error():
    limiter = RateLimiter(limit=0, window_seconds=10)
    with pytest.raises(RateLimitedError) as exc:
        limiter.hit('key')
    assert exc.value.retry_after_seconds == 1

def test_normal_limit_behaviour():
    limiter = RateLimiter(limit=2, window_seconds=1)
    # first two hits succeed
    limiter.hit('user')
    limiter.hit('user')
    # third hit should raise
    with pytest.raises(RateLimitedError):
        limiter.hit('user')
