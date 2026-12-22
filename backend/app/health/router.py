import asyncio
from typing import Literal

from fastapi import APIRouter, Response
from pydantic import BaseModel
from sqlalchemy import text

from app.core.db import get_engine
from app.core.logging import get_logger
from app.core.redis import get_redis

log = get_logger(__name__)
router = APIRouter(prefix="/health", tags=["health"])

State = Literal["ok", "unavailable"]


class Readiness(BaseModel):
    status: State
    database: State
    redis: State


async def _database() -> None:
    async with get_engine().connect() as conn:
        await conn.execute(text("SELECT 1"))


async def _redis() -> None:
    await get_redis().ping()


async def _state(name: str, check: asyncio.Task[None]) -> State:
    try:
        await asyncio.wait_for(check, timeout=3)
    except Exception as exc:
        log.error("readiness_check_failed", dependency=name, exc_info=exc)
        return "unavailable"
    return "ok"


@router.get("/live")
async def live() -> dict[str, str]:
    """The process answers. Dependencies are left out, so their outage does not restart pods."""
    return {"status": "ok"}


@router.get("/ready")
async def ready(response: Response) -> Readiness:
    database, redis = await asyncio.gather(
        _state("database", asyncio.create_task(_database())),
        _state("redis", asyncio.create_task(_redis())),
    )
    healthy = database == redis == "ok"
    if not healthy:
        response.status_code = 503
    return Readiness(status="ok" if healthy else "unavailable", database=database, redis=redis)
