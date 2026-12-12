"""Redis-backed fixed-window rate limiting.

Only authentication-sensitive routes use this today. If Redis is unavailable
the limiter fails open and logs a warning: availability of sign-in must not
depend on the cache tier, while database-backed lockout still protects accounts.
"""

from __future__ import annotations

import logging

from redis.asyncio import Redis

from app.core.config import get_settings
from app.core.exceptions import RateLimitError

logger = logging.getLogger("app.rate_limit")

_client: Redis | None = None


def _get_client() -> Redis:
    global _client
    if _client is None:
        _client = Redis.from_url(get_settings().redis_url, decode_responses=True)
    return _client


async def close_rate_limiter() -> None:
    global _client
    if _client is not None:
        await _client.aclose()
        _client = None


async def enforce_rate_limit(
    key: str,
    *,
    limit: int,
    window_seconds: int = 60,
) -> None:
    if not get_settings().rate_limit_enabled:
        return

    try:
        client = _get_client()
        count = await client.incr(key)
        if count == 1:
            await client.expire(key, window_seconds)
        if count > limit:
            ttl = await client.ttl(key)
            retry_after = ttl if isinstance(ttl, int) and ttl > 0 else window_seconds
            raise RateLimitError(
                "Too many requests. Please try again later.",
                details={"retry_after_seconds": retry_after},
                headers={"Retry-After": str(retry_after)},
            )
    except RateLimitError:
        raise
    except Exception:
        logger.warning("Rate limiter unavailable; allowing request", exc_info=True)
