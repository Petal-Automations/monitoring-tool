"""Numbers about the whole platform for Prometheus. They hold no names and no organization."""

import asyncio
import time
from datetime import UTC, datetime

from prometheus_client import CollectorRegistry, Gauge, generate_latest
from redis.exceptions import RedisError
from sqlalchemy import select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.admin.models import JobRun
from app.admin.service import QUEUES, job_status
from app.core.config import get_settings
from app.core.db import get_engine
from app.core.logging import get_logger
from app.core.redis import get_redis
from app.worker.runs import regular_jobs

log = get_logger(__name__)

# Every replica answers Prometheus, and all of them would ask the database.
KEEP_SECONDS = 15
_lock = asyncio.Lock()
_kept: tuple[float, bytes] = (-KEEP_SECONDS, b"")

HELP = {
    "computers_online": "Computers that reported within three minutes",
    "computers_silent": "Computers that stopped reporting in the last hour without saying goodbye",
    "computers_behind": "Connected computers that cannot get rid of what they recorded",
    "screenshots_unconfirmed": "Uploads of the last day that began but were not completed",
    "emails_waiting": "Notification emails that wait for more than ten minutes",
    "emails_failed": "Notification emails of the last day that were given up",
    "database_connections": "Open connections of the database server",
    "database_connections_max": "Connections that the database server allows",
}


async def _database(registry: CollectorRegistry) -> None:
    async with AsyncSession(get_engine()) as db:
        row = (await db.execute(text("SELECT * FROM platform_numbers()"))).one()
        runs = {run.name: run for run in (await db.scalars(select(JobRun))).all()}
    for name, value in row._mapping.items():
        Gauge(f"workpulse_{name}", HELP[name], registry=registry).set(value)
    late = Gauge("workpulse_job_problem", "1 if a regular job is late or failed", ["task"],
                 registry=registry)  # fmt: skip
    now = datetime.now(UTC)
    for name, every in regular_jobs().items():
        # A new system has not run every job yet.
        late.labels(name).set(job_status(runs.get(name), every, now) in ("late", "failed"))


async def _redis(registry: CollectorRegistry) -> None:
    waiting = Gauge("workpulse_queue_waiting", "Jobs that wait for a worker", ["queue"],
                    registry=registry)  # fmt: skip
    if get_settings().celery_broker_url is None:
        for queue in QUEUES:
            waiting.labels(queue).set(await get_redis().llen(queue))
    else:
        await get_redis().ping()


async def numbers() -> bytes:
    global _kept
    async with _lock:
        if time.monotonic() - _kept[0] < KEEP_SECONDS:
            return _kept[1]
        registry = CollectorRegistry()
        up = Gauge("workpulse_part_up", "1 if the API reaches this part", ["part"],
                   registry=registry)  # fmt: skip
        for part, ask in (("database", _database), ("redis", _redis)):
            try:
                await asyncio.wait_for(ask(registry), timeout=4)
                up.labels(part).set(1)
            except (SQLAlchemyError, RedisError, OSError, TimeoutError) as error:
                log.error("numbers_unavailable", part=part, exc_info=error)
                up.labels(part).set(0)
        _kept = (time.monotonic(), generate_latest(registry))
        return _kept[1]
