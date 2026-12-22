import uuid
from collections import defaultdict
from collections.abc import AsyncIterator, Iterable, Mapping
from dataclasses import dataclass, replace
from datetime import date, datetime
from zoneinfo import ZoneInfo

from sqlalchemy import ColumnElement, delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.analytics.calculation import Used, rule_for, usage_of_day
from app.analytics.models import CategoryRule, DailyUsage, UsageCategory
from app.attendance.calculation import DAY, day_start, working_day
from app.attendance.schemas import AttendanceDay
from app.attendance.service import attendance_days
from app.auth.deps import TenantContext
from app.core.errors import ApiError
from app.employees.models import Employee, EmployeeStatus
from app.employees.service import visible_to, work_plan
from app.monitoring.models import UsageKind, UsageSpan
from app.monitoring.schemas import UsageTotal
from app.monitoring.service import hours_of

MAX_DAYS = 366
# Attendance is calculated for each person and day. More than this takes too long for a page.
MAX_PERSON_DAYS = 80_000
# Employees whose days are calculated together.
CHUNK = 100


@dataclass(frozen=True)
class Scope:
    """Which days and people a number is about. The caller's own limits always come on top."""

    first_day: date
    last_day: date
    team_id: uuid.UUID | None = None
    department_id: uuid.UUID | None = None
    employee_id: uuid.UUID | None = None

    def __post_init__(self) -> None:
        if self.last_day < self.first_day:
            raise ApiError(422, "invalid_range", "The last day must not be before the first day.")
        if self.days > MAX_DAYS:
            raise ApiError(422, "invalid_range", f"Choose at most {MAX_DAYS} days.")
        if not 2000 <= self.first_day.year <= self.last_day.year <= 2100:
            raise ApiError(422, "invalid_range", "Choose days between 2000 and 2100.")

    @property
    def days(self) -> int:
        return (self.last_day - self.first_day).days + 1

    def before(self) -> "Scope":
        """The same number of days, right before."""
        return replace(
            self, first_day=self.first_day - DAY * self.days, last_day=self.first_day - DAY
        )


async def recalculate_usage(
    db: AsyncSession, employee: Employee, moments: Iterable[datetime]
) -> None:
    """Rebuild the usage of every working day that contains one of these moments.

    The employee's row is locked for the same reason as in ``attendance.recalculate``.
    """
    await db.execute(
        select(Employee.id).where(Employee.id == employee.id).with_for_update(key_share=True)
    )
    plan = await work_plan(db, employee, max(moments := list(moments)))
    zone, hours = ZoneInfo(plan.timezone), hours_of(plan.schedule)
    for day in sorted({working_day(moment, hours, zone) for moment in moments}):
        begin, end = day_start(day, hours, zone), day_start(day + DAY, hours, zone)
        rows = await db.execute(
            select(UsageSpan.kind, UsageSpan.name, UsageSpan.started_at, UsageSpan.ended_at).where(
                UsageSpan.employee_id == employee.id,
                UsageSpan.started_at > begin - DAY,
                UsageSpan.started_at < end,
                UsageSpan.ended_at > begin,
            )
        )
        totals = usage_of_day((Used(*row) for row in rows), begin, end)
        await db.execute(
            delete(DailyUsage).where(DailyUsage.employee_id == employee.id, DailyUsage.day == day)
        )
        db.add_all(
            DailyUsage(
                organization_id=employee.organization_id,
                employee_id=employee.id,
                day=day,
                kind=used.kind,
                name=used.name,
                seconds=used.seconds,
                browsing_seconds=used.browsing,
            )
            for used in totals
        )
        await db.flush()


def people_conditions(tenant: TenantContext, scope: Scope) -> list[ColumnElement[bool]]:
    """Whoever worked here in these days, also when they have left since."""
    conditions = [
        Employee.organization_id == tenant.org_id,
        or_(Employee.status == EmployeeStatus.ACTIVE, Employee.left_on >= scope.first_day),
        visible_to(tenant),
    ]
    if scope.employee_id:
        conditions.append(Employee.id == scope.employee_id)
    if scope.team_id:
        conditions.append(Employee.team_id == scope.team_id)
    if scope.department_id:
        conditions.append(Employee.department_id == scope.department_id)
    return conditions


async def people_in(db: AsyncSession, tenant: TenantContext, scope: Scope) -> list[Employee]:
    query = (
        select(Employee)
        .where(*people_conditions(tenant, scope))
        .order_by(Employee.full_name, Employee.id)
    )
    return list(await db.scalars(query))


def assert_quick(people: int, days: int) -> None:
    if people * days > MAX_PERSON_DAYS:
        raise ApiError(
            422,
            "range_too_large",
            "This is too much for one page. Choose fewer days or one team, or make a report.",
        )


async def each_person(
    db: AsyncSession, people: list[Employee], scope: Scope, now: datetime
) -> AsyncIterator[tuple[Employee, list[AttendanceDay]]]:
    """Attendance day by day, newest first, for a few people at a time to save memory."""
    for start in range(0, len(people), CHUNK):
        some = people[start : start + CHUNK]
        days = await attendance_days(db, some, scope.first_day, scope.last_day, now)
        for person in some:
            yield person, days[person.id]


def _usage_conditions(tenant: TenantContext, scope: Scope) -> list[ColumnElement[bool]]:
    return [
        DailyUsage.day.between(scope.first_day, scope.last_day),
        *people_conditions(tenant, scope),
    ]


async def usage_totals(
    db: AsyncSession,
    tenant: TenantContext,
    scope: Scope,
    kind: UsageKind,
    limit: int | None = None,
) -> list[UsageTotal]:
    """Programs or websites with the most time first."""
    total = func.sum(DailyUsage.seconds)
    query = (
        select(DailyUsage.name, total, func.count(DailyUsage.employee_id.distinct()))
        .join(Employee, Employee.id == DailyUsage.employee_id)
        .where(DailyUsage.kind == kind, *_usage_conditions(tenant, scope))
        .group_by(DailyUsage.name)
        .order_by(total.desc(), DailyUsage.name)
        .limit(limit)
    )
    return [
        UsageTotal(name=name, seconds=seconds, employees=people)
        for name, seconds, people in await db.execute(query)
    ]


async def category_rules(db: AsyncSession, org_id: uuid.UUID) -> dict[tuple[str, str], uuid.UUID]:
    rows = await db.execute(
        select(CategoryRule.kind, CategoryRule.name, CategoryRule.category_id).where(
            CategoryRule.organization_id == org_id
        )
    )
    return {(kind, name): category for kind, name, category in rows}


async def categories_of(db: AsyncSession, org_id: uuid.UUID) -> list[UsageCategory]:
    return list(
        await db.scalars(
            select(UsageCategory)
            .where(UsageCategory.organization_id == org_id)
            .order_by(UsageCategory.name)
        )
    )


async def category_seconds(
    db: AsyncSession,
    tenant: TenantContext,
    scope: Scope,
    rules: Mapping[tuple[str, str], uuid.UUID],
) -> dict[uuid.UUID | None, int]:
    """Time in each category. While a website is recorded, only the website counts."""
    rows = await db.execute(
        select(
            DailyUsage.kind,
            DailyUsage.name,
            func.sum(DailyUsage.seconds - DailyUsage.browsing_seconds),
        )
        .join(Employee, Employee.id == DailyUsage.employee_id)
        .where(*_usage_conditions(tenant, scope))
        .group_by(DailyUsage.kind, DailyUsage.name)
    )
    totals: dict[uuid.UUID | None, int] = defaultdict(int)
    for kind, name, seconds in rows:
        totals[rule_for(kind, name, rules)] += seconds
    return totals
