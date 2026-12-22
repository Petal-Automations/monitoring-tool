import hashlib
from collections.abc import Sequence
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import and_, case, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.attendance.calculation import DAY, Hours, shift_on
from app.attendance.models import LeaveRecord
from app.billing.entitlements import entitlements_of
from app.billing.models import Feature
from app.employees.models import Employee
from app.employees.service import work_plan
from app.monitoring.models import MonitoringPolicy, PolicyAssignment, UsageKind
from app.structure.models import Holiday, WorkSchedule

SCREENSHOT = "screenshot"

# How far ahead a device knows its working hours. After longer without contact it records nothing.
WINDOW_DAYS = 8


async def policy_for(db: AsyncSession, employee: Employee) -> MonitoringPolicy:
    """The employee's own policy, or else the team's, or else the default."""
    policy: MonitoringPolicy | None = await db.scalar(
        select(MonitoringPolicy)
        .outerjoin(
            PolicyAssignment,
            and_(
                PolicyAssignment.policy_id == MonitoringPolicy.id,
                or_(
                    PolicyAssignment.employee_id == employee.id,
                    PolicyAssignment.team_id == employee.team_id,
                ),
            ),
        )
        .where(
            MonitoringPolicy.organization_id == employee.organization_id,
            or_(PolicyAssignment.id.is_not(None), MonitoringPolicy.is_default),
        )
        .order_by(
            case(
                (PolicyAssignment.employee_id.is_not(None), 0),
                (PolicyAssignment.team_id.is_not(None), 1),
                else_=2,
            )
        )
        .limit(1)
    )
    if policy is None:
        raise RuntimeError(f"organization {employee.organization_id} has no default policy")
    if policy.take_screenshots:
        plan = await entitlements_of(db, employee.organization_id)
        # While nothing is paid, nothing is recorded at all, so the notice can stay as it is.
        if plan.has_access and Feature.SCREENSHOTS not in plan.features:
            # The employee's notice must not name something that the plan does not contain. The
            # organization's own setting stays, for the case that it changes its plan again.
            db.expunge(policy)
            policy.take_screenshots = False
    return policy


def describe(policy: MonitoringPolicy) -> list[str]:
    """What an employee is told. It must name everything that the policy lets the agent record."""
    lines = [
        "When this computer starts and shuts down, and when you sign out of Windows",
        "When the WorkPulse agent starts, stops and is connected",
        "The computer's name, its Windows version and the agent's version",
    ]
    if not policy.record_activity:
        return lines
    minutes = policy.idle_after_minutes
    when = "during your working hours" if policy.only_scheduled_hours else "while the agent runs"
    lines += [
        f"Whether you use the computer, {when}. After {minutes} minutes without keyboard or mouse "
        "use, or while it is locked, the time counts as idle. Keys and clicks themselves are never "
        "recorded",
        "The breaks that you start and end in the agent. Nothing else is recorded during a break",
        "The people who may see these records also see them as they happen, on a live page",
    ]
    if policy.record_applications:
        lines.append("Which program is in front, by its name. Window titles are never recorded")
    if policy.record_websites:
        lines.append(
            "Which website is in front in Edge or Chrome, by its domain, such as example.com. "
            "Pages, searches and private browsing windows are never recorded"
        )
    if policy.take_screenshots:
        every = _duration(policy.screenshot_seconds)
        lines.append(
            f"A picture of your screens about every {every} while you are active, deleted after "
            f"{policy.screenshot_keep_days} days. The WorkPulse icon shows each picture. None is "
            "taken during breaks, when the computer is idle or locked, or while a private browsing "
            "window or something on your organization's exclusion list is visible"
        )
    return lines


def _duration(seconds: int) -> str:
    if seconds % 60:
        return f"{seconds} seconds"
    return "minute" if seconds == 60 else f"{seconds // 60} minutes"


def recorded_kinds(policy: MonitoringPolicy) -> list[str]:
    """The kinds of data in the notice. A device may only send kinds that its user has accepted."""
    if not policy.record_activity:
        return []
    kinds = ["activity"]
    if policy.record_applications:
        kinds.append(UsageKind.APPLICATION)
    if policy.record_websites:
        kinds.append(UsageKind.WEBSITE)
    if policy.take_screenshots:
        kinds.append(SCREENSHOT)
    return kinds


def notice_version(lines: Sequence[str]) -> str:
    """Changes whenever the text changes, so consent always belongs to exactly what was shown."""
    return hashlib.sha256("\n".join(lines).encode()).hexdigest()[:16]


def hours_of(schedule: WorkSchedule) -> Hours:
    return {d.weekday: (d.start_time, d.end_time) for d in schedule.days}


async def days_off(
    db: AsyncSession, employee: Employee, first: date, last: date
) -> tuple[dict[date, str], dict[date, str]]:
    """Holidays by name, and leave by kind, between two dates."""
    holidays = await db.scalars(
        select(Holiday).where(
            Holiday.organization_id == employee.organization_id,
            Holiday.day.between(first, last),
            or_(Holiday.location_id.is_(None), Holiday.location_id == employee.location_id),
        )
    )
    leave = await db.scalars(
        select(LeaveRecord).where(
            LeaveRecord.employee_id == employee.id,
            LeaveRecord.first_day <= last,
            LeaveRecord.last_day >= first,
        )
    )
    on_leave = {
        first + DAY * i: record.kind
        for record in leave
        for i in range((last - first).days + 1)
        if record.first_day <= first + DAY * i <= record.last_day
    }
    return {h.day: h.name for h in holidays}, on_leave


async def recording_windows(
    db: AsyncSession, employee: Employee, now: datetime
) -> list[tuple[datetime, datetime]]:
    """The coming shifts in which recording is allowed, without holidays and leave."""
    if not (await entitlements_of(db, employee.organization_id)).has_access:
        return []
    plan = await work_plan(db, employee, now)
    first = plan.today - DAY  # a night shift can have started yesterday
    days = [first + DAY * i for i in range(WINDOW_DAYS + 1)]
    holidays, leave = await days_off(db, employee, days[0], days[-1])
    zone, hours = ZoneInfo(plan.timezone), hours_of(plan.schedule)
    shifts = (shift_on(day, hours, zone) for day in days if day not in holidays | leave)
    return [s for s in shifts if s and s[1] > now]


async def windows_of(
    db: AsyncSession, employee: Employee, policy: MonitoringPolicy, now: datetime
) -> list[tuple[datetime, datetime]]:
    """When the agent may record. Never, while the organization has no subscription."""
    if policy.only_scheduled_hours:
        return await recording_windows(db, employee, now)
    has_access = (await entitlements_of(db, employee.organization_id)).has_access
    return always(now) if has_access else []


async def fingerprint(db: AsyncSession, employee: Employee, now: datetime) -> str:
    """Changes when anything in the device's policy changes, including working hours."""
    policy = await policy_for(db, employee)
    parts = [
        *describe(policy),
        *policy.excluded_applications,
        "|",
        *policy.excluded_websites,
        *(
            f"{start:%s}-{end:%s}"
            for start, end in await windows_of(db, employee, policy, now)
            # Without working hours the window moves on all the time, and only its end matters.
            if policy.only_scheduled_hours
        ),
        str((await entitlements_of(db, employee.organization_id)).has_access),
        # Windows reach a week ahead, so a device refreshes them at least every day.
        f"{now:%Y-%m-%d}",
    ]
    return hashlib.sha256("\n".join(parts).encode()).hexdigest()[:16]


def always(now: datetime) -> list[tuple[datetime, datetime]]:
    now = now.astimezone(UTC)
    return [(now - timedelta(hours=1), now + DAY * WINDOW_DAYS)]


def is_excluded(domain: str, excluded: Sequence[str]) -> bool:
    return any(domain == d or domain.endswith("." + d) for d in excluded)
