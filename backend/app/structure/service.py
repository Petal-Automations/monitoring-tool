import uuid
from datetime import time

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import not_found
from app.structure.models import (
    Department,
    Holiday,
    Location,
    Team,
    WorkSchedule,
    WorkScheduleDay,
)
from app.structure.schemas import ScheduleDay


def standard_week(org_id: uuid.UUID) -> WorkSchedule:
    """The schedule that every organization starts with, Monday to Friday."""
    return WorkSchedule(
        organization_id=org_id,
        name="Standard week",
        is_default=True,
        days=[
            WorkScheduleDay(
                organization_id=org_id,
                weekday=weekday,
                start_time=time(9),
                end_time=time(18),
                break_minutes=60,
            )
            for weekday in range(5)
        ],
    )


async def owned[T: (Department, Holiday, Location, Team, WorkSchedule)](
    db: AsyncSession, model: type[T], org_id: uuid.UUID, row_id: uuid.UUID
) -> T:
    row = await db.get(model, row_id, with_for_update=True)
    if row is None or row.organization_id != org_id:
        raise not_found(f"The {model.__name__.removeprefix('Work').lower()}")
    return row


def set_days(schedule: WorkSchedule, days: list[ScheduleDay]) -> None:
    """Replace the working days, changing existing rows in place."""
    current = {day.weekday: day for day in schedule.days}
    schedule.days = [
        current.get(d.weekday)
        or WorkScheduleDay(organization_id=schedule.organization_id, weekday=d.weekday)
        for d in sorted(days, key=lambda d: d.weekday)
    ]
    for row, wanted in zip(schedule.days, sorted(days, key=lambda d: d.weekday), strict=True):
        row.start_time = wanted.start_time
        row.end_time = wanted.end_time
        row.break_minutes = wanted.break_minutes
