"""The numbers that a summary or an answer may use. Only SQL and arithmetic, no AI."""

import uuid
from collections import defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timedelta
from enum import StrEnum

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.checking import Fact
from app.ai.names import Names
from app.analytics import service as analytics
from app.analytics.calculation import Metrics
from app.analytics.router import category_totals
from app.analytics.service import Scope
from app.auth.deps import TenantContext
from app.employees.models import Employee
from app.employees.service import visible_to
from app.monitoring.models import UsageKind
from app.organizations.permissions import Permission
from app.structure.models import Department, Team

HOUR = 3600
TOP = 5
MOST_GROUPS = 12
# "Unusual" is measured against the four weeks before.
USUAL = timedelta(days=28)
UNUSUAL_POINTS = 20
UNUSUAL_HOURS = 2
FEWEST_DAYS = 3


class Measure(StrEnum):
    ATTENDANCE_RATE = "attendance_rate"
    PRESENT_DAYS = "present_days"
    ABSENT_DAYS = "absent_days"
    LEAVE_DAYS = "leave_days"
    LATE_DAYS = "late_days"
    WORKED_HOURS = "worked_hours"
    PLANNED_HOURS = "planned_hours"
    OVERTIME_HOURS = "overtime_hours"
    ACTIVE_HOURS = "active_hours"
    IDLE_HOURS = "idle_hours"
    ACTIVE_SHARE = "active_share"
    BREAK_HOURS = "break_hours"


def _share(part: int, rest: int) -> float | None:
    return 100 * part / (part + rest) if part + rest else None


@dataclass(frozen=True)
class _Kind:
    label: str
    unit: str
    of: Callable[[Metrics], float | None]


MEASURES = {
    Measure.ATTENDANCE_RATE: _Kind(
        "attendance rate", "%", lambda m: _share(m.present_days, m.absent_days)
    ),
    Measure.PRESENT_DAYS: _Kind("days present", "days", lambda m: m.present_days),
    Measure.ABSENT_DAYS: _Kind("days absent", "days", lambda m: m.absent_days),
    Measure.LEAVE_DAYS: _Kind("days on leave", "days", lambda m: m.leave_days),
    Measure.LATE_DAYS: _Kind("late arrivals", "days", lambda m: m.late_days),
    Measure.WORKED_HOURS: _Kind("time worked", "h", lambda m: m.worked_seconds / HOUR),
    Measure.PLANNED_HOURS: _Kind("time planned", "h", lambda m: m.planned_seconds / HOUR),
    Measure.OVERTIME_HOURS: _Kind("overtime", "h", lambda m: m.overtime_seconds / HOUR),
    Measure.ACTIVE_HOURS: _Kind(
        "active time (keyboard or mouse input)", "h", lambda m: m.active_seconds / HOUR
    ),
    Measure.IDLE_HOURS: _Kind("idle time (no input)", "h", lambda m: m.idle_seconds / HOUR),
    Measure.ACTIVE_SHARE: _Kind(
        "active share of active and idle time",
        "%",
        lambda m: _share(m.active_seconds, m.idle_seconds),
    ),
    Measure.BREAK_HOURS: _Kind("breaks", "h", lambda m: m.break_seconds / HOUR),
}


_ACTIVE = MEASURES[Measure.ACTIVE_SHARE]
# Label, unit, the smallest change that is worth a look, and how to calculate the value.
_USUAL: tuple[tuple[str, str, float, Callable[[Metrics], float | None]], ...] = (
    (_ACTIVE.label, _ACTIVE.unit, UNUSUAL_POINTS, _ACTIVE.of),
    (
        "time worked on a day present",
        "h",
        UNUSUAL_HOURS,
        lambda m: m.worked_seconds / HOUR / m.present_days,
    ),
)


def number(value: float) -> str:
    text = f"{value:.1f}"
    return text.removesuffix(".0")


def shown(value: float, unit: str) -> str:
    if unit == "days" and value == 1:
        return "1 day"
    return f"{number(value)}{unit}" if unit == "%" else f"{number(value)} {unit}"


def change(now: float, before: float, unit: str) -> str:
    # From the rounded values, so that a reader who checks it gets the same.
    difference = round(now, 1) - round(before, 1)
    if abs(difference) < 0.05:
        return "no change"
    size = abs(difference)
    amount = f"{number(size)} percentage points" if unit == "%" else shown(size, unit)
    return f"{amount} {'more' if difference > 0 else 'less'}"


def day_name(day: date) -> str:
    return f"{day:%A} {day.day} {day:%B %Y}"


def days_text(scope: Scope) -> str:
    if scope.days == 1:
        return day_name(scope.first_day)
    return f"{day_name(scope.first_day)} to {day_name(scope.last_day)} ({scope.days} days)"


@dataclass
class Facts:
    names: Names
    items: list[Fact] = field(default_factory=list)
    # Codes of things that limit what the facts can say. The page explains them.
    notes: list[str] = field(default_factory=list)

    def add(self, label: str, value: str) -> None:
        self.items.append(Fact(f"F{len(self.items) + 1}", label, value))

    def measure(
        self, who: str, measure: Measure, now: Metrics, before: Metrics | None = None
    ) -> None:
        kind = MEASURES[measure]
        value = kind.of(now)
        if value is None:
            return
        text = shown(value, kind.unit)
        earlier = kind.of(before) if before else None
        if earlier is not None:
            text += f" (before: {shown(earlier, kind.unit)}, {change(value, earlier, kind.unit)})"
        self.add(f"{who}, {kind.label}", text)


@dataclass
class Numbers:
    """Attendance over some days, added up in every way that a fact needs."""

    total: Metrics = field(default_factory=Metrics)
    people: dict[uuid.UUID, Metrics] = field(default_factory=dict)
    days: dict[date, Metrics] = field(default_factory=lambda: defaultdict(Metrics))
    employees: dict[uuid.UUID, Employee] = field(default_factory=dict)


async def read(db: AsyncSession, tenant: TenantContext, scope: Scope, now: datetime) -> Numbers:
    people = await analytics.people_in(db, tenant, scope)
    analytics.assert_quick(len(people), scope.days)
    found = Numbers(employees={person.id: person for person in people})
    async for person, days in analytics.each_person(db, people, scope, now):
        own = found.people[person.id] = Metrics()
        for day in days:
            own.add(day)
            found.total.add(day)
            found.days[day.day].add(day)
    # Whoever neither worked nor was expected, such as before the first working day, does not count.
    found.people = {person: own for person, own in found.people.items() if own != Metrics()}
    return found


async def visible_names(db: AsyncSession, tenant: TenantContext) -> Names:
    """Everyone whom this person can see, and the names of all others, to keep them out."""
    seen = dict(await _people(db, tenant, only_visible=True))
    others = await _people(db, tenant, only_visible=False)
    return Names(seen.items(), [name for person_id, name in others if person_id not in seen])


async def _people(
    db: AsyncSession, tenant: TenantContext, *, only_visible: bool
) -> list[tuple[uuid.UUID, str]]:
    query = select(Employee.id, Employee.full_name).where(Employee.organization_id == tenant.org_id)
    if only_visible:
        query = query.where(visible_to(tenant))
    rows = await db.execute(query.order_by(Employee.full_name, Employee.id))
    return [(row[0], row[1]) for row in rows]


async def groups_of(
    db: AsyncSession, tenant: TenantContext, by: str, people: Iterable[Employee]
) -> dict[uuid.UUID, str]:
    """Names of the teams or departments that these people are in, and of no others."""
    model = Team if by == "team" else Department
    ids = {person.team_id if by == "team" else person.department_id for person in people}
    rows = await db.execute(
        select(model.id, model.name).where(
            model.organization_id == tenant.org_id, model.id.in_(ids - {None})
        )
    )
    return {row[0]: row[1] for row in rows}


def by_group(found: Numbers, by: str) -> dict[uuid.UUID | None, Metrics]:
    groups: dict[uuid.UUID | None, Metrics] = defaultdict(Metrics)
    for person_id, metrics in found.people.items():
        person = found.employees[person_id]
        groups[person.team_id if by == "team" else person.department_id].merge(metrics)
    return groups


async def summary(
    db: AsyncSession,
    tenant: TenantContext,
    names: Names,
    scope: Scope,
    now: datetime,
    today: date,
    *,
    share_usage_names: bool,
) -> Facts:
    """What a manager would look up for these days, and what has changed."""
    facts = Facts(names)
    before = scope.before()
    usual_scope = replace(
        scope, first_day=scope.first_day - USUAL, last_day=scope.first_day - timedelta(days=1)
    )
    current = await read(db, tenant, scope, now)
    earlier = await read(db, tenant, before, now)
    usual = await read(db, tenant, usual_scope, now)
    if scope.last_day >= today:
        facts.notes.append("day_not_over")
    if not current.people:
        return facts

    facts.add("Everyone in this selection, employees", number(len(current.people)))
    for measure in Measure:
        facts.measure("Everyone in this selection", measure, current.total, earlier.total)

    if scope.team_id is None and scope.employee_id is None:
        await _team_facts(db, tenant, facts, current)
    if scope.employee_id is None:
        _people_facts(facts, current)
    if 1 < scope.days <= 14:
        for day in sorted(current.days):
            for measure in (Measure.ATTENDANCE_RATE, Measure.LATE_DAYS, Measure.ACTIVE_SHARE):
                facts.measure(day_name(day), measure, current.days[day])
    _unusual_facts(facts, current, usual)
    if Permission.ACTIVITY_READ in tenant.permissions:
        await _usage_facts(db, tenant, facts, scope, share_usage_names=share_usage_names)
    return facts


async def _team_facts(
    db: AsyncSession, tenant: TenantContext, facts: Facts, current: Numbers
) -> None:
    teams = await groups_of(db, tenant, "team", current.employees.values())
    if len(teams) < 2:
        return
    metrics = by_group(current, "team")
    largest = sorted(teams, key=lambda t: (-metrics[t].planned_seconds, teams[t]))
    if len(largest) > MOST_GROUPS:
        facts.notes.append("largest_teams_only")
    for team in largest[:MOST_GROUPS]:
        for measure in (
            Measure.ATTENDANCE_RATE,
            Measure.LATE_DAYS,
            Measure.OVERTIME_HOURS,
            Measure.IDLE_HOURS,
            Measure.ACTIVE_SHARE,
        ):
            facts.measure(f"Team {teams[team]}", measure, metrics[team])


def _people_facts(facts: Facts, current: Numbers) -> None:
    for measure, least in (
        (Measure.LATE_DAYS, 2),
        (Measure.ABSENT_DAYS, 2),
        (Measure.OVERTIME_HOURS, 1),
    ):
        ranked = sorted(
            ((MEASURES[measure].of(m) or 0, person) for person, m in current.people.items()),
            key=lambda row: (-row[0], current.employees[row[1]].full_name),
        )
        for value, person in ranked[:TOP]:
            if value >= least:
                facts.measure(facts.names.code(person), measure, current.people[person])


def _unusual_facts(facts: Facts, current: Numbers, usual: Numbers) -> None:
    """People whose own numbers differ clearly from their four weeks before."""
    found: list[tuple[float, str, str]] = []
    for person, now in current.people.items():
        before = usual.people.get(person)
        if before is None or min(now.present_days, before.present_days) < FEWEST_DAYS:
            continue
        for label, unit, large, of in _USUAL:
            value, earlier = of(now), of(before)
            if value is None or earlier is None or abs(value - earlier) < large:
                continue
            text = (
                f"{shown(value, unit)} (own 28 days before: {shown(earlier, unit)}, "
                f"{change(value, earlier, unit)})"
            )
            name = f"Clear change for {facts.names.code(person)}, {label}"
            found.append((abs(value - earlier) / large, name, text))
    for _, name, text in sorted(found, key=lambda row: (-row[0], row[1]))[:TOP]:
        facts.add(name, text)


async def _usage_facts(
    db: AsyncSession,
    tenant: TenantContext,
    facts: Facts,
    scope: Scope,
    *,
    share_usage_names: bool,
) -> None:
    for row in await category_totals(db, tenant, scope):
        name = f"Category {row.name}" if row.name else "Programs and websites without a category"
        facts.add(f"{name}, time in front", shown(row.seconds / HOUR, "h"))
    if not share_usage_names:
        facts.notes.append("usage_names_hidden")
        return
    for kind, what in ((UsageKind.APPLICATION, "Program"), (UsageKind.WEBSITE, "Website")):
        for used in await analytics.usage_totals(db, tenant, scope, kind, 10):
            facts.add(f"{what} {used.name}, time in front", shown(used.seconds / HOUR, "h"))
