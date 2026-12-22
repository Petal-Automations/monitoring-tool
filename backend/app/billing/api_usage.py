"""How often each organization calls the API, for the staff of the platform.

Each process counts in its memory and adds its numbers to Redis twice a minute, so a request never
waits for this and never fails because of it. An hourly job copies the numbers to the usage records.
"""

import asyncio
import uuid
from collections import Counter
from contextlib import suppress
from datetime import UTC, date, datetime, timedelta

from redis.exceptions import RedisError

from app.core.logging import get_logger
from app.core.redis import get_redis

INTERVAL = 30.0
# The job needs today and yesterday.
KEEP = timedelta(days=3)

_counted: Counter[tuple[date, str]] = Counter()


def key_of(day: date) -> str:
    return f"api-usage:{day.isoformat()}"


def count_request(org_id: uuid.UUID) -> None:
    """Call this only with an organization that the caller is proven to belong to."""
    _counted[datetime.now(UTC).date(), str(org_id)] += 1


async def flush() -> None:
    """Hand the numbers over. Without Redis they stay here for the next time."""
    waiting = dict(_counted)
    _counted.clear()
    if not waiting:
        return
    try:
        async with get_redis().pipeline(transaction=True) as pipe:
            for (day, org_id), requests in waiting.items():
                pipe.hincrby(key_of(day), org_id, requests)
            for day in {day for day, _ in waiting}:
                pipe.expire(key_of(day), KEEP)
            await pipe.execute()
    except RedisError as error:
        _counted.update(waiting)
        get_logger(__name__).warning("api_usage_waits", error=type(error).__name__)


async def keep_flushing(stop: asyncio.Event) -> None:
    while not stop.is_set():
        with suppress(TimeoutError):
            await asyncio.wait_for(stop.wait(), INTERVAL)
        await flush()
