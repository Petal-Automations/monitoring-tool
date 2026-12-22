"""Tells open live pages that something changed.

The news holds no data, so nothing can leak with it.
"""

import uuid

from redis.exceptions import RedisError

from app.core.logging import get_logger
from app.core.redis import get_redis

log = get_logger(__name__)


def channel(org_id: uuid.UUID) -> str:
    return f"live:{org_id}"


async def announce(org_id: uuid.UUID) -> None:
    try:
        await get_redis().publish(channel(org_id), "changed")
    except RedisError as error:
        # Pages also ask by themselves from time to time, so they are only a little late.
        log.warning("live_announce_failed", error=type(error).__name__)
