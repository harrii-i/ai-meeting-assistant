"""Fixed-window rate limiting backed by Redis, keyed by client IP and scope."""

import logging
import time
from collections.abc import Callable

from fastapi import Request
from redis.exceptions import RedisError

from app.core.config import get_settings
from app.core.errors import RateLimitError
from app.core.redis import get_redis

logger = logging.getLogger(__name__)


class RateLimiter:
    def __init__(
        self,
        scope: str,
        limit: Callable[[], int],
        window_seconds: Callable[[], int],
    ) -> None:
        # Limits are read lazily so configuration changes (and tests) take effect without reimporting.
        self.scope = scope
        self.limit = limit
        self.window_seconds = window_seconds

    async def __call__(self, request: Request) -> None:
        if not get_settings().rate_limit_enabled:
            return
        limit, window = self.limit(), self.window_seconds()
        client = request.client.host if request.client else "unknown"
        now = time.time()
        bucket = int(now // window)
        key = f"ratelimit:{self.scope}:{client}:{bucket}"
        try:
            async with get_redis().pipeline(transaction=True) as pipe:
                pipe.incr(key)
                pipe.expire(key, window + 1)
                count, _ = await pipe.execute()
        except RedisError:
            # Fail open: an outage of the limiter shouldn't take authentication down with it.
            logger.warning("Rate limiter unavailable; allowing request", exc_info=True, extra={"scope": self.scope})
            return
        if int(count) > limit:
            retry_after = max(1, int((bucket + 1) * window - now))
            raise RateLimitError(headers={"Retry-After": str(retry_after)}, details={"retry_after": retry_after})


auth_rate_limit = RateLimiter(
    "auth",
    limit=lambda: get_settings().rate_limit_auth_requests,
    window_seconds=lambda: get_settings().rate_limit_auth_window_seconds,
)
