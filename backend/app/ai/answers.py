"""Turns a plan that the model wrote into numbers. The model never reaches the database.

Codes that the caller cannot see do not exist here, and every query has the caller's own limits.
"""

import uuid
from dataclasses import replace
from datetime import date, datetime, timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.facts import (
    HOUR,
    MEASURES,
    Facts,
    Measure,
    Numbers,
    by_group,
    change,
    day_name,
    groups_of,
    number,
    read,
    shown,
)
from app.ai.names import Names
from app.ai.schemas import Group, Plan
from app.analytics import service as analytics
from app.analytics.calculation import Metrics
from app.analytics.router import category_totals
from app.analytics.service import Scope
from app.auth.deps import TenantContext
from app.core.errors import ApiError
from app.monitoring.models import UsageKind
from app.organizations.permissions import Permission

ROWS = 20
USAGE = (Group.CATEGORY, Group.APPLICATION, Group.WEBSITE)
type Row = tuple[str, Metrics, Metrics | None]


class Catalogue:
    """The teams and departments that someone can see, each with a code."""

    def __init__(self, teams: dict[uuid.UUID, str], departments: dict[uuid.UUID, str]) -> None:
        self.teams = _coded("T", teams)
        self.departments = _coded("D", departments)

    def text(self) -> str:
        rows = [f"{code}: {name}" for code, (_, name) in self.teams.items()]
        others = [f"{code}: {name}" for code, (_, name) in self.departments.items()]
        return (
            "<teams>\n" + "\n".join(rows) + "\n</teams>\n"
            "<departments>\n" + "\n".join(others) + "\n</departments>"
        )


def _coded(letter: str, names: dict[uuid.UUID, str]) -> dict[str, tuple[uuid.UUID, str]]:
    ordered = sorted(names.items(), key=lambda row: (row[1].lower(), str(row[0])))
    return {f"{letter}{i}": row for i, row in enumerate(ordered, 1)}


async def catalogue(db: AsyncSession, tenant: TenantContext, today: date) -> Catalogue:
    people = await analytics.people_in(db, tenant, Scope(today - timedelta(days=365), today))
    return Catalogue(
        await groups_of(db, tenant, "team", people),
        await groups_of(db, tenant, "department", people),
    )


def scope_for(plan: Plan, known: Catalogue, names: Names) -> tuple[Scope, Scope | None, str]:
    """The days and people of a plan, a period to compare with, and both in words."""
    where, limits = [], {}
    for code, field, options in (
        (plan.team, "team_id", known.teams),
        (plan.department, "department_id", known.departments),
    ):
        if code:
            if code not in options:
                raise ApiError(404, "unknown_name", "This team or department was not found.")
            limits[field] = options[code][0]
            where.append(f"{field.removesuffix('_id')} {options[code][1]}")
    if plan.employee:
        person = names.person(plan.employee)
        if person is None:
            raise ApiError(404, "unknown_name", "This person was not found.")
        limits["employee_id"] = person
        where.append(plan.employee)
    scope = Scope(plan.first_day, plan.last_day, **limits)
    compare = None
    if plan.compare_first_day and plan.compare_last_day:
        compare = replace(scope, first_day=plan.compare_first_day, last_day=plan.compare_last_day)
    return scope, compare, ", ".join(where) or "everyone whom the reader can see"


async def answer(
    db: AsyncSession,
    tenant: TenantContext,
    names: Names,
    plan: Plan,
    scope: Scope,
    compare: Scope | None,
    now: datetime,
    today: date,
    *,
    share_usage_names: bool,
) -> Facts:
    facts = Facts(names)
    if scope.last_day >= today:
        facts.notes.append("day_not_over")
    if plan.group_by in USAGE:
        await _usage(db, tenant, facts, plan, scope, compare, share_usage_names=share_usage_names)
        return facts
    current = await read(db, tenant, scope, now)
    earlier = await read(db, tenant, compare, now) if compare else None
    if not current.people:
        return facts
    measures = list(dict.fromkeys(plan.measures))[:4] or [Measure.ATTENDANCE_RATE]
    facts.add("Everyone in this selection, employees", number(len(current.people)))
    for measure in measures:
        facts.measure(
            "Everyone in this selection", measure, current.total, earlier.total if earlier else None
        )
    if plan.group_by == Group.NONE:
        return facts
    rows = await _rows(db, tenant, names, plan.group_by, current, earlier)
    rows = _ordered(rows, plan, measures[0])
    limit = max(1, min(plan.limit, ROWS))
    # Days are only useful in their order and without gaps, so there can be a month of them.
    if plan.group_by == Group.DAY and plan.order == "name":
        limit = 31
    if len(rows) > limit:
        facts.notes.append("more_rows")
    for name, metrics, before in rows[:limit]:
        for measure in measures:
            facts.measure(name, measure, metrics, before)
    return facts


async def _rows(
    db: AsyncSession,
    tenant: TenantContext,
    names: Names,
    by: Group,
    current: Numbers,
    earlier: Numbers | None,
) -> list[Row]:
    if by == Group.EMPLOYEE:
        people = sorted(current.people, key=lambda p: current.employees[p].full_name.lower())
        return [
            (names.code(p), current.people[p], earlier.people.get(p) if earlier else None)
            for p in people
        ]
    if by in (Group.TEAM, Group.DEPARTMENT):
        titles = await groups_of(db, tenant, by, current.employees.values())
        before = by_group(earlier, by) if earlier else {}
        rows = [
            (
                f"{by.capitalize()} {titles[key]}" if key else f"People without a {by}",
                metrics,
                before.get(key),
            )
            for key, metrics in by_group(current, by).items()
        ]
        return sorted(rows, key=lambda row: row[0].lower())
    periods: dict[date, Metrics] = {}
    for day in sorted(current.days):
        start = day
        if by == Group.WEEK:
            start = day - timedelta(days=day.weekday())
        elif by == Group.MONTH:
            start = day.replace(day=1)
        periods.setdefault(start, Metrics()).merge(current.days[day])
    return [(_period_name(start, by), metrics, None) for start, metrics in periods.items()]


def _period_name(start: date, by: Group) -> str:
    if by == Group.WEEK:
        return f"Week from {day_name(start)}"
    return f"{start:%B %Y}" if by == Group.MONTH else day_name(start)


def _ordered(rows: list[Row], plan: Plan, first: Measure) -> list[Row]:
    if plan.order == "name":
        return rows
    known = [(MEASURES[first].of(row[1]), row) for row in rows]
    ranked = [(value, row) for value, row in known if value is not None]
    if plan.order == "highest":
        # Nobody asks for the most of something and means people who have none of it.
        ranked = [(value, row) for value, row in ranked if value > 0]
    ranked.sort(key=lambda item: item[0], reverse=plan.order == "highest")
    return [row for _, row in ranked]


async def _usage(
    db: AsyncSession,
    tenant: TenantContext,
    facts: Facts,
    plan: Plan,
    scope: Scope,
    compare: Scope | None,
    *,
    share_usage_names: bool,
) -> None:
    if Permission.ACTIVITY_READ not in tenant.permissions:
        raise ApiError(403, "permission_denied", "You may not see programs and websites.")
    by = plan.group_by
    if by != Group.CATEGORY and not share_usage_names:
        facts.notes.append("usage_names_hidden")
        by = Group.CATEGORY
    now, before = (
        await _hours(db, tenant, by, scope),
        await _hours(db, tenant, by, compare) if compare else {},
    )
    ranked = sorted(now, key=lambda name: now[name], reverse=plan.order != "lowest")
    limit = max(1, min(plan.limit, ROWS))
    if len(ranked) > limit:
        facts.notes.append("more_rows")
    for name in ranked[:limit]:
        text = shown(now[name], "h")
        if compare:
            earlier = before.get(name, 0)
            text += f" (before: {shown(earlier, 'h')}, {change(now[name], earlier, 'h')})"
        facts.add(f"{name}, time in front", text)


async def _hours(
    db: AsyncSession, tenant: TenantContext, by: Group, scope: Scope
) -> dict[str, float]:
    if by == Group.CATEGORY:
        return {
            f"Category {row.name}" if row.name else "Programs and websites without a category": (
                row.seconds / HOUR
            )
            for row in await category_totals(db, tenant, scope)
        }
    kind = UsageKind.APPLICATION if by == Group.APPLICATION else UsageKind.WEBSITE
    title = "Program" if by == Group.APPLICATION else "Website"
    return {
        f"{title} {row.name}": row.seconds / HOUR
        for row in await analytics.usage_totals(db, tenant, scope, kind)
    }
