"""Fixed-window rate limits held in Redis, shared by every API replica."""

import hashlib
from dataclasses import dataclass

from redis.exceptions import RedisError

from app.core.errors import ApiError
from app.core.logging import get_logger
from app.core.redis import get_redis

log = get_logger(__name__)

# INCR and EXPIRE run together, so a crash between them cannot leave a counter that never expires.
_HIT = """
local n = redis.call('INCR', KEYS[1])
if n == 1 then redis.call('EXPIRE', KEYS[1], ARGV[1]) end
return {n, redis.call('TTL', KEYS[1])}
"""


@dataclass(frozen=True)
class Limit:
    name: str
    max_hits: int
    window_seconds: int

    def key(self, subject: str) -> str:
        # Subjects can be email addresses, so only a digest reaches Redis.
        return f"rl:{self.name}:{hashlib.sha256(subject.encode()).hexdigest()[:32]}"


async def enforce(limit: Limit, subject: str) -> None:
    """Count one attempt. Fails closed: these limits protect credentials."""
    try:
        hits, ttl = await get_redis().eval(_HIT, 1, limit.key(subject), str(limit.window_seconds))
    except RedisError as exc:
        log.error("rate_limit_unavailable", limit=limit.name, exc_info=exc)
        raise ApiError(503, "unavailable", "Please try again in a moment.") from exc
    if int(hits) > limit.max_hits:
        log.warning("rate_limited", limit=limit.name)
        raise ApiError(
            429,
            "rate_limited",
            "Too many attempts. Please wait and try again.",
            {"Retry-After": str(max(int(ttl), 1))},
        )


async def reset(limit: Limit, subject: str) -> None:
    await get_redis().delete(limit.key(subject))
