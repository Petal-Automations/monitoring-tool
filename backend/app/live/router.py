"""Who is working right now, and a connection that says when that changes."""

import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from typing import Annotated

import anyio
from fastapi import APIRouter, Depends, Query, WebSocket, WebSocketDisconnect
from pydantic import ValidationError
from redis.asyncio.client import PubSub
from redis.exceptions import RedisError
from redis.exceptions import TimeoutError as RedisTimeout
from sqlalchemy import ColumnElement, select

from app.attendance.service import current_days
from app.auth.deps import DbSession, TenantContext, authenticate, resolve_tenant, tenant_with
from app.core.db import get_db
from app.core.errors import ApiError
from app.core.logging import get_logger
from app.core.pagination import Pagination
from app.core.ratelimit import Limit, enforce
from app.core.redis import get_listening_redis
from app.devices.models import Device
from app.devices.service import is_online
from app.employees.models import Employee
from app.employees.service import active_employees
from app.live.schemas import Hello, LiveCounts, LiveOut, LivePerson, State
from app.live.service import channel
from app.monitoring.models import ActivityKind
from app.organizations.permissions import Permission
from app.structure.models import Department, Team

router = APIRouter(prefix="/live", tags=["live"])
log = get_logger(__name__)

Viewer = Annotated[TenantContext, Depends(tenant_with(Permission.ACTIVITY_READ))]

CONNECTIONS = Limit("live-connections", 30, 60)
# Before anyone is known. A whole office can share one address.
CONNECTIONS_PER_IP = Limit("live-connections-ip", 600, 60)
HELLO_SECONDS = 10
# How often a connection proves again that its user may still have it.
CHECK_SECONDS = 60
# Changes in between are one message, so a busy organization does not flood its pages.
QUIET_SECONDS = 2.0
# A page that hears nothing for longer knows that its connection is dead.
HERE_SECONDS = 20

# With several computers, the first of these counts.
_ORDER: list[State] = ["active", "break", "idle", "connected", "offline"]


def _state(device: Device, now: datetime) -> tuple[State, datetime]:
    if not is_online(device, now):
        return "offline", device.last_seen_at
    if device.doing is None or device.doing_since is None:
        return "connected", device.last_seen_at
    return ActivityKind(device.doing).value, device.doing_since


async def people_now(
    db: DbSession, now: datetime, conditions: list[ColumnElement[bool]]
) -> list[LivePerson]:
    rows = await db.execute(
        select(Employee.id, Employee.full_name, Team.name, Department.name, Device)
        .outerjoin(Team, Team.id == Employee.team_id)
        .outerjoin(Department, Department.id == Employee.department_id)
        .outerjoin(Device, (Device.employee_id == Employee.id) & Device.revoked_at.is_(None))
        .where(*conditions)
        .order_by(Employee.full_name, Employee.id)
    )
    people: dict[uuid.UUID, LivePerson] = {}
    for employee_id, name, team, department, device in rows:
        current: tuple[State, datetime | None] = (
            _state(device, now) if device else ("offline", None)
        )
        entry = LivePerson(
            employee_id=employee_id,
            employee_name=name,
            team_name=team,
            department_name=department,
            state=current[0],
            since=current[1],
            program=device.program if current[0] == "active" else None,
            website=device.website if current[0] == "active" else None,
            device_name=device.name if device else None,
            last_seen_at=device.last_seen_at if device else None,
        )
        known = people.get(employee_id)
        if known is None or _rank(entry) < _rank(known):
            people[employee_id] = entry
    return list(people.values())


@router.get("")
async def live(
    db: DbSession,
    tenant: Viewer,
    page: Pagination,
    team_id: uuid.UUID | None = None,
    department_id: uuid.UUID | None = None,
    state: State | None = None,
    search: Annotated[str | None, Query(max_length=100)] = None,
    employee_id: uuid.UUID | None = None,
) -> LiveOut:
    """What each employee does now, as far as it is recorded."""
    now = datetime.now(UTC)
    conditions = active_employees(tenant, team_id, department_id, search)
    if employee_id:
        conditions.append(Employee.id == employee_id)
    people = await people_now(db, now, conditions)
    counts = LiveCounts()
    for person in people:
        field = "on_break" if person.state == "break" else person.state
        setattr(counts, field, getattr(counts, field) + 1)
    chosen = [p for p in people if state in (None, p.state)]
    items = chosen[page.offset : page.offset + page.page_size]
    if Permission.ATTENDANCE_READ in tenant.permissions:
        await add_attendance(db, now, items)
    return LiveOut(
        at=now,
        counts=counts,
        items=items,
        total=len(chosen),
        page=page.page,
        page_size=page.page_size,
    )


async def add_attendance(db: DbSession, now: datetime, items: list[LivePerson]) -> None:
    query = select(Employee).where(Employee.id.in_([p.employee_id for p in items]))
    days = await current_days(db, (await db.scalars(query)).all(), now)
    for person in items:
        day = days[person.employee_id]
        person.first_in, person.attendance_seconds = day.first_in, day.attendance_seconds


def _rank(person: LivePerson) -> tuple[int, float]:
    return _ORDER.index(person.state), -(person.since.timestamp() if person.since else 0)


async def _authorize(hello: Hello) -> uuid.UUID:
    """The same checks as for a request. Returns the user."""
    async with asynccontextmanager(get_db)() as db:
        current = await authenticate(db, hello.token)
        tenant = await resolve_tenant(db, current.user, hello.organization_id)
        if Permission.ACTIVITY_READ not in tenant.permissions:
            raise ApiError(403, "forbidden", "You do not have permission to do this.")
        return current.user.id


@router.websocket("/changes")
async def changes(socket: WebSocket) -> None:
    """Sends ``ready`` once, ``changed`` when ``GET /live`` has news, and ``here`` in quiet times.

    It closes with 4401 when the token is no longer valid. The page then connects with a new one.
    """
    await socket.accept()
    try:
        await enforce(CONNECTIONS_PER_IP, socket.client.host if socket.client else "unknown")
        with anyio.fail_after(HELLO_SECONDS):
            hello = Hello.model_validate_json(await socket.receive_text())
        user_id = await _authorize(hello)
        await enforce(CONNECTIONS, str(user_id))
        async with _subscription(hello.organization_id) as news:
            await socket.send_text("ready")
            async with anyio.create_task_group() as tasks:
                tasks.start_soon(_forward, socket, news)
                tasks.start_soon(_keep_authorized, hello)
                tasks.start_soon(_until_closed, socket)
    except* (WebSocketDisconnect, _Closed):
        pass
    except* (ValidationError, TimeoutError):
        await _close(socket, 4400)
    except* ApiError as group:
        error = group.exceptions[0]
        code = error.status if isinstance(error, ApiError) else 500
        await _close(socket, 4000 + code)
    except* RedisError as group:
        log.error("live_connection_failed", error=type(group.exceptions[0]).__name__)
        await _close(socket, 1013)


class _Closed(Exception):
    pass


async def _close(socket: WebSocket, code: int) -> None:
    try:
        await socket.close(code)
    except (RuntimeError, WebSocketDisconnect):
        # The page left first.
        return


@asynccontextmanager
async def _subscription(org_id: uuid.UUID) -> AsyncIterator[PubSub]:
    async with get_listening_redis().pubsub() as news:
        await news.subscribe(channel(org_id))
        # Wait for the confirmation, so that nothing after "ready" is missed.
        if await news.get_message(timeout=2) is None:
            raise RedisTimeout("The subscription was not confirmed.")
        yield news


async def _forward(socket: WebSocket, news: PubSub) -> None:
    said = anyio.current_time()
    while True:
        message = await news.get_message(timeout=1.0)
        if message is None and anyio.current_time() - said < HERE_SECONDS:
            continue
        if message is not None:
            await anyio.sleep(QUIET_SECONDS)
            while await news.get_message(timeout=0) is not None:
                pass
        await socket.send_text("here" if message is None else "changed")
        said = anyio.current_time()


async def _keep_authorized(hello: Hello) -> None:
    while True:
        await anyio.sleep(CHECK_SECONDS)
        await _authorize(hello)


async def _until_closed(socket: WebSocket) -> None:
    # The page has nothing more to say. Reading is how the server notices that it left.
    while (await socket.receive())["type"] != "websocket.disconnect":
        pass
    raise _Closed
