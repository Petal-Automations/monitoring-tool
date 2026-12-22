"""What each report contains. Files are made from these tables in ``files``."""

import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from typing import Any, Literal
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.analytics import service as analytics
from app.analytics.calculation import Metrics, rule_for
from app.analytics.service import Scope
from app.auth.deps import TenantContext
from app.billing.models import UsageRecord
from app.devices.models import Device
from app.devices.service import issues_of, status_of
from app.employees.models import Employee
from app.monitoring.models import UsageKind
from app.organizations.models import OrganizationSettings
from app.organizations.permissions import Permission
from app.reports.schemas import ReportKind
from app.screenshots.models import Screenshot, ScreenshotView
from app.screenshots.service import visible
from app.structure.models import Department, Team

# text: as it is; count: whole number; duration: seconds; share: 0 to 1; moment: with date and time;
# clock: time of day. Moments and clock times are already in the time zone to show.
type ColumnKind = Literal["text", "count", "duration", "share", "day", "moment", "clock"]
type Row = list[Any]


@dataclass(frozen=True)
class Column:
    title: str
    kind: ColumnKind = "text"
    width: int = 10


@dataclass
class Table:
    title: str
    columns: list[Column]
    rows: AsyncIterator[Row]
    # How to read the numbers. Shown in the PDF.
    notes: list[str] = field(default_factory=list)


WORKED = (
    "Worked time is active and idle time together. On corrected days it is attendance without "
    "breaks."
)
OVERTIME = "Overtime is worked time beyond the planned hours of the same day."
STATUS = {
    "present": "Present",
    "absent": "Absent",
    "leave": "Leave",
    "holiday": "Holiday",
    "day_off": "Day off",
    "expected": "Not here yet",
}
NAME = Column("Employee", width=24)
TEAM = Column("Team", width=16)
DEPARTMENT = Column("Department", width=16)


@dataclass(frozen=True)
class Source:
    db: AsyncSession
    tenant: TenantContext
    scope: Scope
    now: datetime

    async def names(self, model: type[Team] | type[Department]) -> dict[uuid.UUID | None, str]:
        rows = await self.db.execute(
            select(model.id, model.name).where(model.organization_id == self.tenant.org_id)
        )
        return {row[0]: row[1] for row in rows}

    async def zone(self) -> ZoneInfo:
        settings = await self.db.get_one(OrganizationSettings, self.tenant.org_id)
        return ZoneInfo(settings.timezone)

    async def people(self) -> list[Employee]:
        return await analytics.people_in(self.db, self.tenant, self.scope)


async def _attendance(source: Source) -> Table:
    teams = await source.names(Team)
    people = await source.people()

    async def rows() -> AsyncIterator[Row]:
        async for person, days in analytics.each_person(
            source.db, people, source.scope, source.now
        ):
            for day in reversed(days):
                zone = ZoneInfo(day.timezone)
                yield [
                    day.employee_name,
                    teams.get(person.team_id),
                    day.day,
                    STATUS[day.status],
                    day.first_in and day.first_in.astimezone(zone),
                    day.last_out and day.last_out.astimezone(zone),
                    day.attendance_seconds,
                    day.break_seconds,
                    day.worked_seconds,
                    day.late_seconds,
                    day.timezone,
                    "Yes" if day.adjustment_reason else "",
                ]

    return Table(
        "Attendance",
        [
            NAME,
            TEAM,
            Column("Day", "day", 11),
            Column("Status", width=11),
            Column("First in", "clock", 8),
            Column("Last out", "clock", 8),
            Column("Attendance", "duration", 11),
            Column("Breaks", "duration", 9),
            Column("Worked", "duration", 9),
            Column("Late", "duration", 9),
            Column("Time zone", width=15),
            Column("Corrected", width=9),
        ],
        rows(),
        ["Attendance is the time from the first to the last activity of a working day.", WORKED],
    )


def _per_person(
    title: str,
    columns: list[Column],
    values: Callable[[Metrics], Row],
    notes: list[str],
) -> Callable[[Source], Awaitable[Table]]:
    async def table(source: Source) -> Table:
        teams, departments = await source.names(Team), await source.names(Department)
        people = await source.people()

        async def rows() -> AsyncIterator[Row]:
            async for person, days in analytics.each_person(
                source.db, people, source.scope, source.now
            ):
                metrics = Metrics()
                for day in days:
                    metrics.add(day)
                yield [
                    person.full_name,
                    teams.get(person.team_id),
                    departments.get(person.department_id),
                    *values(metrics),
                ]

        return Table(title, [NAME, TEAM, DEPARTMENT, *columns], rows(), notes)

    return table


def _share(part: int, whole: int) -> float | None:
    return part / whole if whole else None


async def _overtime(source: Source) -> Table:
    teams = await source.names(Team)
    people = await source.people()

    async def rows() -> AsyncIterator[Row]:
        async for person, days in analytics.each_person(
            source.db, people, source.scope, source.now
        ):
            for day in reversed(days):
                if day.overtime_seconds:
                    yield [
                        day.employee_name,
                        teams.get(person.team_id),
                        day.day,
                        day.planned_seconds,
                        day.worked_seconds,
                        day.overtime_seconds,
                    ]

    return Table(
        "Overtime",
        [
            NAME,
            TEAM,
            Column("Day", "day", 11),
            Column("Planned", "duration"),
            Column("Worked", "duration"),
            Column("Overtime", "duration"),
        ],
        rows(),
        [OVERTIME, WORKED, "Only days with overtime are listed."],
    )


def _usage(title: str, column: str, kind: UsageKind) -> Callable[[Source], Awaitable[Table]]:
    async def table(source: Source) -> Table:
        totals = await analytics.usage_totals(source.db, source.tenant, source.scope, kind)
        rules = await analytics.category_rules(source.db, source.tenant.org_id)
        names = {
            c.id: c.name for c in await analytics.categories_of(source.db, source.tenant.org_id)
        }
        whole = sum(row.seconds for row in totals)

        async def rows() -> AsyncIterator[Row]:
            for row in totals:
                category = rule_for(kind, row.name, rules)
                yield [
                    row.name,
                    names.get(category, "Unclassified") if category else "Unclassified",
                    row.seconds,
                    _share(row.seconds, whole),
                    row.employees,
                ]

        return Table(
            title,
            [
                Column(column, width=34),
                Column("Category", width=18),
                Column("Active time", "duration", 12),
                Column("Share", "share", 8),
                Column("Employees", "count", 10),
            ],
            rows(),
            [
                "The time in which it was in front while the person was active. Categories are the "
                "organization's own choice."
            ],
        )

    return table


def _groups(
    title: str, model: type[Team] | type[Department], key: str
) -> Callable[[Source], Awaitable[Table]]:
    async def table(source: Source) -> Table:
        names = await source.names(model)
        found: dict[uuid.UUID | None, tuple[Metrics, list[int]]] = {}
        async for person, days in analytics.each_person(
            source.db, await source.people(), source.scope, source.now
        ):
            metrics, people = found.setdefault(getattr(person, key), (Metrics(), [0]))
            people[0] += 1
            for day in days:
                metrics.add(day)

        async def rows() -> AsyncIterator[Row]:
            for group in sorted(found, key=lambda g: (g is None, names.get(g, "").lower())):
                m, people = found[group]
                yield [
                    names.get(group, f"No {title.lower().removesuffix('s')}"),
                    people[0],
                    m.present_days,
                    m.absent_days,
                    m.leave_days,
                    m.late_days,
                    m.worked_seconds,
                    m.active_seconds,
                    m.idle_seconds,
                    m.overtime_seconds,
                ]

        return Table(
            title,
            [
                Column(title.removesuffix("s"), width=24),
                Column("Employees", "count"),
                Column("Days present", "count"),
                Column("Days absent", "count"),
                Column("Days of leave", "count"),
                Column("Late days", "count"),
                Column("Worked", "duration"),
                Column("Active", "duration"),
                Column("Idle", "duration"),
                Column("Overtime", "duration"),
            ],
            rows(),
            ["Days count one for each employee and day.", WORKED, OVERTIME],
        )

    return table


async def _screenshots(source: Source) -> Table:
    zone, scope = await source.zone(), source.scope
    midnight = datetime.min.time()
    views = (
        select(func.count())
        .where(ScreenshotView.screenshot_id == Screenshot.id)
        .correlate(Screenshot)
        .scalar_subquery()
    )
    query = (
        select(
            Employee.full_name,
            Device.name,
            Screenshot.taken_at,
            Screenshot.program,
            Screenshot.expires_at,
            views,
        )
        .join(Employee, Employee.id == Screenshot.employee_id)
        .join(Device, Device.id == Screenshot.device_id)
        .where(
            Screenshot.taken_at >= datetime.combine(scope.first_day, midnight, zone),
            Screenshot.taken_at
            < datetime.combine(scope.last_day + timedelta(days=1), midnight, zone),
            visible(source.now),
            *analytics.people_conditions(source.tenant, source.scope),
        )
        .order_by(Employee.full_name, Employee.id, Screenshot.taken_at)
    )

    async def rows() -> AsyncIterator[Row]:
        result = await source.db.stream(query.execution_options(yield_per=1000))
        async for name, device, taken_at, program, expires_at, viewed in result:
            yield [
                name,
                device,
                taken_at.astimezone(zone),
                program,
                viewed,
                expires_at.astimezone(zone),
            ]

    return Table(
        "Screenshots",
        [
            NAME,
            Column("Computer", width=18),
            Column("Taken", "moment", 16),
            Column("Program", width=22),
            Column("Times viewed", "count"),
            Column("Deleted on", "moment", 16),
        ],
        rows(),
        [f"A list without the images. Times are in {zone.key}."],
    )


ISSUES = {
    "clock_wrong": "Clock is wrong",
    "events_waiting": "Records waiting to be sent",
    "events_lost": "Records lost",
    "agent_error": "Agent error",
    "notice_waiting": "Notice not accepted yet",
}


async def _devices(source: Source) -> Table:
    zone = await source.zone()
    query = (
        select(Employee.full_name, Device)
        .join(Device, Device.employee_id == Employee.id)
        .where(
            Device.revoked_at.is_(None), *analytics.people_conditions(source.tenant, source.scope)
        )
        .order_by(Employee.full_name, Employee.id, Device.name)
    )

    async def rows() -> AsyncIterator[Row]:
        result = await source.db.stream(query.execution_options(yield_per=1000))
        async for name, device in result:
            yield [
                name,
                device.name,
                "Connected" if status_of(device, source.now) == "online" else "Not connected",
                device.last_seen_at.astimezone(zone),
                device.os_version,
                device.agent_version,
                ", ".join(ISSUES[issue] for issue in issues_of(device)),
            ]

    at = source.now.astimezone(zone).strftime("%Y-%m-%d %H:%M")
    return Table(
        "Device status",
        [
            NAME,
            Column("Computer", width=18),
            Column("Status", width=13),
            Column("Last contact", "moment", 16),
            Column("Windows version", width=22),
            Column("Agent", width=9),
            Column("Problems", width=26),
        ],
        rows(),
        [f"The status at {at} ({zone.key}), when this report was made."],
    )


async def _subscription(source: Source) -> Table:
    query = (
        select(UsageRecord)
        .where(
            UsageRecord.organization_id == source.tenant.org_id,
            UsageRecord.day.between(source.scope.first_day, source.scope.last_day),
        )
        .order_by(UsageRecord.day.desc())
    )

    async def rows() -> AsyncIterator[Row]:
        for record in await source.db.scalars(query):
            yield [
                record.day,
                record.plan_name or "",
                record.employees,
                record.seats,
                round(record.storage_bytes / 1_000_000),
            ]

    return Table(
        "Subscription usage",
        [
            Column("Day", "day", 11),
            Column("Plan", width=18),
            Column("Active employees", "count", 14),
            Column("Seats", "count"),
            Column("Storage in MB", "count", 14),
        ],
        rows(),
        ["The highest numbers of each day in UTC, for the whole organization."],
    )


# The permission that opens the same data in the application, and the function that reads it.
REPORTS: dict[ReportKind, tuple[Permission, Callable[[Source], Awaitable[Table]]]] = {
    ReportKind.ATTENDANCE: (Permission.ATTENDANCE_READ, _attendance),
    ReportKind.WORKING_HOURS: (
        Permission.ATTENDANCE_READ,
        _per_person(
            "Working hours",
            [
                Column("Days present", "count"),
                Column("Days absent", "count"),
                Column("Planned", "duration"),
                Column("Worked", "duration"),
                Column("Breaks", "duration"),
                Column("Overtime", "duration"),
            ],
            lambda m: [
                m.present_days,
                m.absent_days,
                m.planned_seconds,
                m.worked_seconds,
                m.break_seconds,
                m.overtime_seconds,
            ],
            [WORKED, OVERTIME],
        ),
    ),
    ReportKind.ACTIVE_IDLE: (
        Permission.ATTENDANCE_READ,
        _per_person(
            "Active and idle time",
            [
                Column("Active", "duration"),
                Column("Idle", "duration"),
                Column("Breaks", "duration"),
                Column("Active share", "share"),
            ],
            lambda m: [
                m.active_seconds,
                m.idle_seconds,
                m.break_seconds,
                _share(m.active_seconds, m.active_seconds + m.idle_seconds),
            ],
            [
                "Idle means no keyboard or mouse input. Reading, calls and meetings can look idle, "
                "so these numbers do not measure how well someone works."
            ],
        ),
    ),
    ReportKind.OVERTIME: (Permission.ATTENDANCE_READ, _overtime),
    ReportKind.APPLICATIONS: (
        Permission.ACTIVITY_READ,
        _usage("Applications", "Application", UsageKind.APPLICATION),
    ),
    ReportKind.WEBSITES: (
        Permission.ACTIVITY_READ,
        _usage("Websites", "Website", UsageKind.WEBSITE),
    ),
    ReportKind.TEAMS: (Permission.ATTENDANCE_READ, _groups("Teams", Team, "team_id")),
    ReportKind.DEPARTMENTS: (
        Permission.ATTENDANCE_READ,
        _groups("Departments", Department, "department_id"),
    ),
    ReportKind.SCREENSHOTS: (Permission.SCREENSHOTS_READ, _screenshots),
    ReportKind.DEVICES: (Permission.DEVICES_READ, _devices),
    ReportKind.SUBSCRIPTION: (Permission.BILLING_READ, _subscription),
}


async def make_table(
    db: AsyncSession, tenant: TenantContext, kind: ReportKind, scope: Scope
) -> Table:
    return await REPORTS[kind][1](Source(db, tenant, scope, datetime.now(UTC)))


def describe_days(first: date, last: date) -> str:
    return f"{first:%d %b %Y}" if first == last else f"{first:%d %b %Y} to {last:%d %b %Y}"
