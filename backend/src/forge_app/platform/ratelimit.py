"""A small in-process sliding-window rate limiter.

Good enough for one backend process. With several instances each would count separately,
so this moves to Postgres or Redis when a second instance is deployed (TECHNICAL_DEBT.md).
"""

import math
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field

from fastapi import status

from forge_app.platform.errors import AppError


class RateLimitedError(AppError):
    status_code = status.HTTP_429_TOO_MANY_REQUESTS
    code = "rate_limited"

    def __init__(self, retry_after_seconds: int) -> None:
        super().__init__("Too many attempts. Try again later.")
        self.retry_after_seconds = retry_after_seconds


@dataclass
class RateLimiter:
    limit: int
    window_seconds: float
    clock: Callable[[], float] = time.monotonic
    _hits: dict[str, deque[float]] = field(default_factory=dict)

    def hit(self, key: str) -> None:
        """Record an attempt for ``key``; raise ``RateLimitedError`` when over the limit."""
        now = self.clock()
        hits = self._hits.setdefault(key, deque())
        while hits and hits[0] <= now - self.window_seconds:
            hits.popleft()
        if self.limit <= 0:
            raise RateLimitedError(1)
        if len(hits) >= self.limit:
            retry_after = math.ceil(hits[0] + self.window_seconds - now)
            raise RateLimitedError(max(retry_after, 1))
        hits.append(now)
        if len(self._hits) > 100_000:  # bound memory under a flood of distinct keys
            self._hits = {
                k: v for k, v in self._hits.items() if v and v[-1] > now - self.window_seconds
            }

    def reset(self) -> None:
        self._hits.clear()
