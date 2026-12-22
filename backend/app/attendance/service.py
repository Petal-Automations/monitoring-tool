import uuid
from collections.abc import Iterable, Sequence
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.attendance.calculation import DAY, Span, day_start, shift_on, summarize, working_day
from app.attendance.models import AttendanceAdjustment, AttendanceRecord, LeaveRecord
from app.attendance.schemas import AttendanceDay, Status
from app.auth.deps import TenantContext
from app.core.errors import ApiError
from app.employees.models import Employee
from app.employees.service import work_plan
from app.monitoring import service as monitoring
from app.monitoring.models import ActivitySpan
from app.organizations.models import OrganizationSettings
from app.structure.models import Holiday, Location, WorkSchedule

MAX_RANGE_DAYS = 92


async def check_range(
    db: AsyncSession, tenant: TenantContext, first_day: date, last_day: date
) -> ZoneInfo:
    """Validate a range of days and return the organization's time zone."""
    if last_day < first_day:
        raise ApiError(422, "invalid_range", "The last day must not be before the first day.")
    if (last_day - first_day).days >= MAX_RANGE_DAYS:
        raise ApiError(422, "invalid_range", f"Choose at most {MAX_RANGE_DAYS} days.")
    settings = await db.get_one(OrganizationSettings, tenant.org_id)
    return ZoneInfo(settings.timezone)


async def recalculate(db: AsyncSession, employee: Employee, moments: Iterable[datetime]) -> None:
    """Rebuild the attendance of every working day that contains one of these moments.

    The caller holds the lock of one device. Two devices of the same person can arrive together, so
    the employee's row is locked as well, and the later one sees the spans of the earlier one.
    A full lock would deadlock, because both already hold a key share lock from storing their spans.
    """
    await db.execute(
        select(Employee.id).where(Employee.id == employee.id).with_for_update(key_share=True)
    )
    plan = await work_plan(db, employee, max(moments := list(moments)))
    zone, hours = ZoneInfo(plan.timezone), monitoring.hours_of(plan.schedule)
    days = {working_day(moment, hours, zone) for moment in moments}
    holidays, leave = await monitoring.days_off(db, employee, min(days), max(days))
    for day in sorted(days):
        begin, end = day_start(day, hours, zone), day_start(day + DAY, hours, zone)
        rows = await db.execute(
            select(ActivitySpan.kind, ActivitySpan.started_at, ActivitySpan.ended_at).where(
                ActivitySpan.employee_id == employee.id,
                ActivitySpan.started_at > begin - DAY,
                ActivitySpan.started_at < end,
                ActivitySpan.ended_at > begin,
            )
        )
        totals = summarize((Span(*row) for row in rows), begin, end)
        if totals is None:
            continue
        shift = shift_on(day, hours, zone) if day not in holidays | leave else None
        late = 0
        if shift:
            allowed = plan.schedule.grace_minutes * 60
            seconds = round((totals.first_in - shift[0]).total_seconds())
            late = seconds if seconds > allowed else 0
        values = {
            "first_in": totals.first_in,
            "last_out": totals.last_out,
            "active_seconds": totals.active,
            "idle_seconds": totals.idle,
            "break_seconds": totals.on_break,
            "expected_start": shift[0] if shift else None,
            "late_seconds": late,
        }
        await db.execute(
            insert(AttendanceRecord)
            .values(
                organization_id=employee.organization_id,
                employee_id=employee.id,
                day=day,
                **values,
            )
            .on_conflict_do_update(index_elements=["employee_id", "day"], set_=values)
        )


async def attendance_days(
    db: AsyncSession, people: Sequence[Employee], first: date, last: date, now: datetime
) -> dict[uuid.UUID, list[AttendanceDay]]:
    """Attendance of several employees for each day of a range, newest day first."""
    if not people:
        return {}
    org_id, ids = people[0].organization_id, [p.id for p in people]
    settings = await db.get_one(OrganizationSettings, org_id)
    locations = {
        row.id: row
        for row in await db.scalars(select(Location).where(Location.organization_id == org_id))
    }
    schedules = {
        row.id: row
        for row in await db.scalars(
            select(WorkSchedule).where(WorkSchedule.organization_id == org_id)
        )
    }
    default = next(s for s in schedules.values() if s.is_default)
    records = {
        (row.employee_id, row.day): row
        for row in await db.scalars(
            select(AttendanceRecord).where(
                AttendanceRecord.employee_id.in_(ids), AttendanceRecord.day.between(first, last)
            )
        )
    }
    adjustments = {
        (row.employee_id, row.day): row  # the latest one wins
        for row in await db.scalars(
            select(AttendanceAdjustment)
            .where(
                AttendanceAdjustment.employee_id.in_(ids),
                AttendanceAdjustment.day.between(first, last),
            )
            .order_by(AttendanceAdjustment.created_at)
        )
    }
    holidays = {
        (row.day, row.location_id): row.name
        for row in await db.scalars(
            select(Holiday).where(
                Holiday.organization_id == org_id, Holiday.day.between(first, last)
            )
        )
    }
    leave = (
        await db.scalars(
            select(LeaveRecord).where(
                LeaveRecord.employee_id.in_(ids),
                LeaveRecord.first_day <= last,
                LeaveRecord.last_day >= first,
            )
        )
    ).all()

    result: dict[uuid.UUID, list[AttendanceDay]] = {}
    for person in people:
        schedule = schedules[person.schedule_id] if person.schedule_id else default
        location = locations[person.location_id] if person.location_id else None
        zone = ZoneInfo(location.timezone if location else settings.timezone)
        hours = monitoring.hours_of(schedule)
        grace = timedelta(minutes=schedule.grace_minutes)
        pauses = {d.weekday: timedelta(minutes=d.break_minutes) for d in schedule.days}
        rows = result[person.id] = []
        current = working_day(now, hours, zone)
        for i in range((last - first).days, -1, -1):
            day = first + DAY * i
            holiday = holidays.get((day, None)) or holidays.get((day, person.location_id))
            on_leave = any(
                entry.employee_id == person.id and entry.first_day <= day <= entry.last_day
                for entry in leave
            )
            shift = shift_on(day, hours, zone)
            rows.append(
                _one_day(
                    person,
                    day,
                    records.get((person.id, day)),
                    adjustments.get((person.id, day)),
                    zone=zone,
                    holiday=holiday,
                    on_leave=on_leave,
                    shift=shift,
                    grace=grace,
                    pause=pauses.get(day.weekday(), timedelta()),
                    now=now,
                    is_current=day == current,
                )
            )
    return result


async def one_day(db: AsyncSession, employee: Employee, day: date, now: datetime) -> AttendanceDay:
    return (await attendance_days(db, [employee], day, day, now))[employee.id][0]


async def current_days(
    db: AsyncSession, people: Sequence[Employee], now: datetime
) -> dict[uuid.UUID, AttendanceDay]:
    """The working day that runs now for each employee, in their own time zone."""
    around = now.date()
    days = await attendance_days(db, people, around - DAY, around + DAY, now)
    return {key: next(day for day in rows if day.is_current) for key, rows in days.items()}


def _one_day(
    person: Employee,
    day: date,
    record: AttendanceRecord | None,
    adjustment: AttendanceAdjustment | None,
    *,
    zone: ZoneInfo,
    holiday: str | None,
    on_leave: bool,
    shift: tuple[datetime, datetime] | None,
    grace: timedelta,
    pause: timedelta,
    now: datetime,
    is_current: bool,
) -> AttendanceDay:
    times = adjustment or record
    late = record.late_seconds if record else 0
    attendance = round((times.last_out - times.first_in).total_seconds()) if times else 0
    active = record.active_seconds if record else 0
    idle = record.idle_seconds if record else 0
    on_break = record.break_seconds if record else 0
    worked = max(attendance - on_break, 0) if adjustment else active + idle
    # Without a hiring date, the person counts from the day on which they were added.
    begun = person.hired_on or person.created_at.astimezone(zone).date()
    employed = begun <= day and (person.left_on is None or day <= person.left_on)
    planned = 0
    if shift and shift[0] <= now and (employed or times) and not holiday and not on_leave:
        planned = max(round((shift[1] - shift[0] - pause).total_seconds()), 0)
    if adjustment:
        expected = record.expected_start if record else shift[0] if shift else None
        delay = adjustment.first_in - expected if expected else timedelta()
        late = round(delay.total_seconds()) if delay > grace else 0
    status: Status
    if times:
        status = "present"
    elif on_leave:
        status = "leave"
    elif holiday:
        status = "holiday"
    elif shift is None or not employed:
        status = "day_off"
    elif now < shift[0] + grace:
        status = "expected"
    else:
        status = "absent"
    return AttendanceDay(
        employee_id=person.id,
        employee_name=person.full_name,
        day=day,
        timezone=zone.key,
        status=status,
        holiday=holiday,
        first_in=times.first_in if times else None,
        last_out=times.last_out if times else None,
        attendance_seconds=attendance,
        active_seconds=active,
        idle_seconds=idle,
        break_seconds=on_break,
        worked_seconds=worked,
        planned_seconds=planned,
        overtime_seconds=max(worked - planned, 0),
        late_seconds=0 if on_leave or holiday else late,
        adjustment_reason=adjustment.reason if adjustment else None,
        is_current=is_current,
    )
