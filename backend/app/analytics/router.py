import uuid
from collections import defaultdict
from datetime import UTC, date, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert

from app.analytics import service
from app.analytics.calculation import Metrics, rule_for
from app.analytics.models import CategoryRule, Rating, UsageCategory
from app.analytics.schemas import (
    AttendanceAnalytics,
    CategoryIn,
    CategoryOut,
    CategoryPatch,
    CategoryTotal,
    GroupBy,
    GroupMetrics,
    Interval,
    MetricsOut,
    Period,
    RuleIn,
    RuleOut,
    UsageAnalytics,
    UsageRow,
)
from app.analytics.service import Scope
from app.audit import service as audit
from app.auth.deps import DbSession, TenantContext, tenant_with
from app.core.errors import ApiError, not_found
from app.core.integrity import flush_or_reject
from app.monitoring.models import UsageKind
from app.organizations.permissions import Permission
from app.structure.models import Department, Team

analytics = APIRouter(prefix="/analytics", tags=["analytics"])
categories = APIRouter(prefix="/categories", tags=["analytics"])

AttendanceReader = Annotated[TenantContext, Depends(tenant_with(Permission.ATTENDANCE_READ))]
ActivityReader = Annotated[TenantContext, Depends(tenant_with(Permission.ACTIVITY_READ))]
CategoryManager = Annotated[TenantContext, Depends(tenant_with(Permission.CATEGORIES_MANAGE))]

NAME_TAKEN = "There is already a category with this name."
SHOWN = 200
MAX_RULES = 5000


def _scope(
    first_day: date,
    last_day: date,
    team_id: uuid.UUID | None = None,
    department_id: uuid.UUID | None = None,
    employee_id: uuid.UUID | None = None,
) -> Scope:
    return Scope(first_day, last_day, team_id, department_id, employee_id)


InScope = Annotated[Scope, Depends(_scope)]


def _period_start(day: date, interval: Interval) -> date:
    if interval == "week":
        return day - timedelta(days=day.weekday())
    return day.replace(day=1) if interval == "month" else day


@analytics.get("/attendance")
async def attendance_analytics(
    scope: InScope, db: DbSession, tenant: AttendanceReader, interval: Interval = "day"
) -> AttendanceAnalytics:
    """Attendance, active and idle time over a range, and the same number of days before it."""
    now = datetime.now(UTC)
    people = await service.people_in(db, tenant, scope)
    service.assert_quick(len(people), 2 * scope.days)
    total, previous = Metrics(), Metrics()
    dates = [scope.first_day + timedelta(days=i) for i in range(scope.days)]
    periods = {_period_start(day, interval): Metrics() for day in dates}
    async for _, days in service.each_person(db, people, scope, now):
        for day in days:
            total.add(day)
            periods[_period_start(day.day, interval)].add(day)
    before = scope.before()
    async for _, days in service.each_person(
        db, await service.people_in(db, tenant, before), before, now
    ):
        for day in days:
            previous.add(day)
    starts = sorted(periods)
    ends = [start - timedelta(days=1) for start in starts[1:]] + [scope.last_day]
    return AttendanceAnalytics(
        first_day=scope.first_day,
        last_day=scope.last_day,
        people=len(people),
        total=MetricsOut.model_validate(total),
        previous=MetricsOut.model_validate(previous),
        periods=[
            Period(
                first_day=max(start, scope.first_day),
                last_day=end,
                metrics=MetricsOut.model_validate(periods[start]),
            )
            for start, end in zip(starts, ends, strict=True)
        ],
    )


@analytics.get("/groups")
async def group_analytics(
    scope: InScope, by: GroupBy, db: DbSession, tenant: AttendanceReader
) -> list[GroupMetrics]:
    """The same numbers for each employee, team or department, in the order of their names."""
    people = await service.people_in(db, tenant, scope)
    service.assert_quick(len(people), scope.days)
    return await groups(db, tenant, scope, by)


async def groups(
    db: DbSession, tenant: TenantContext, scope: Scope, by: GroupBy
) -> list[GroupMetrics]:
    people = await service.people_in(db, tenant, scope)
    names: dict[uuid.UUID, str] = {}
    if by != "employee":
        model = Team if by == "team" else Department
        rows = await db.execute(
            select(model.id, model.name).where(model.organization_id == tenant.org_id)
        )
        names = {row[0]: row[1] for row in rows}
    found: dict[uuid.UUID | None, Metrics] = defaultdict(Metrics)
    count: dict[uuid.UUID | None, int] = defaultdict(int)
    async for person, days in service.each_person(db, people, scope, datetime.now(UTC)):
        key: uuid.UUID | None = person.id
        if by == "employee":
            names[person.id] = person.full_name
        else:
            key = person.team_id if by == "team" else person.department_id
        count[key] += 1
        for day in days:
            found[key].add(day)
    result = [
        GroupMetrics(
            id=key,
            name=names[key] if key else None,
            people=count[key],
            metrics=MetricsOut.model_validate(metrics),
        )
        for key, metrics in found.items()
    ]
    return sorted(result, key=lambda group: (group.name is None, (group.name or "").lower()))


@analytics.get("/usage")
async def usage_analytics(
    scope: InScope, kind: UsageKind, db: DbSession, tenant: ActivityReader
) -> UsageAnalytics:
    """Programs or websites with their categories, the most used first."""
    totals = await service.usage_totals(db, tenant, scope, kind)
    rules = await service.category_rules(db, tenant.org_id)
    return UsageAnalytics(
        kind=kind,
        seconds=sum(row.seconds for row in totals),
        count=len(totals),
        rows=[
            UsageRow(**row.model_dump(), category_id=rule_for(kind, row.name, rules))
            for row in totals[:SHOWN]
        ],
    )


@analytics.get("/categories")
async def category_analytics(
    scope: InScope, db: DbSession, tenant: ActivityReader
) -> list[CategoryTotal]:
    """Time with a program or website in front, by category. Nothing counts twice."""
    return await category_totals(db, tenant, scope)


async def category_totals(
    db: DbSession, tenant: TenantContext, scope: Scope
) -> list[CategoryTotal]:
    rules = await service.category_rules(db, tenant.org_id)
    known = {c.id: c for c in await service.categories_of(db, tenant.org_id)}
    # A category that was deleted a moment ago counts as none.
    rules = {key: category for key, category in rules.items() if category in known}
    totals = await service.category_seconds(db, tenant, scope, rules)
    result = [
        CategoryTotal(
            category_id=key,
            name=known[key].name if key else None,
            rating=Rating(known[key].rating) if key else None,
            seconds=seconds,
        )
        for key, seconds in totals.items()
    ]
    return sorted(result, key=lambda row: (row.category_id is None, -row.seconds))


# Categories


@categories.get("")
async def list_categories(db: DbSession, tenant: ActivityReader) -> list[CategoryOut]:
    return [CategoryOut.model_validate(c) for c in await service.categories_of(db, tenant.org_id)]


async def _get(db: DbSession, tenant: TenantContext, category_id: uuid.UUID) -> UsageCategory:
    category = await db.scalar(
        select(UsageCategory)
        .where(UsageCategory.id == category_id, UsageCategory.organization_id == tenant.org_id)
        .with_for_update()
    )
    if category is None:
        raise not_found("The category")
    return category


def _record(
    db: DbSession,
    request: Request,
    tenant: TenantContext,
    action: str,
    category_id: uuid.UUID | None,
    details: dict[str, object],
) -> None:
    audit.record(
        db,
        request,
        action,
        actor_id=tenant.user.id,
        org_id=tenant.org_id,
        target_type="category",
        target_id=category_id,
        details=details,
    )


@categories.post("", status_code=201)
async def create_category(
    body: CategoryIn, request: Request, db: DbSession, tenant: CategoryManager
) -> CategoryOut:
    category = UsageCategory(id=uuid.uuid4(), organization_id=tenant.org_id, **body.model_dump())
    db.add(category)
    await flush_or_reject(db, NAME_TAKEN)
    _record(db, request, tenant, "category.created", category.id, body.model_dump())
    return CategoryOut.model_validate(category)


@categories.patch("/{category_id}")
async def change_category(
    category_id: uuid.UUID,
    body: CategoryPatch,
    request: Request,
    db: DbSession,
    tenant: CategoryManager,
) -> CategoryOut:
    category = await _get(db, tenant, category_id)
    changes: dict[str, object] = {}
    for field, value in body.model_dump(exclude_unset=True).items():
        if value is not None and value != getattr(category, field):
            changes[field] = {"from": getattr(category, field), "to": value}
            setattr(category, field, value)
    if changes:
        await flush_or_reject(db, NAME_TAKEN)
        _record(db, request, tenant, "category.updated", category.id, changes)
    return CategoryOut.model_validate(category)


@categories.delete("/{category_id}", status_code=204)
async def delete_category(
    category_id: uuid.UUID, request: Request, db: DbSession, tenant: CategoryManager
) -> Response:
    """Its programs and websites are in no category afterwards."""
    category = await _get(db, tenant, category_id)
    _record(db, request, tenant, "category.deleted", category.id, {"name": category.name})
    await db.delete(category)
    return Response(status_code=204)


@categories.get("/rules")
async def list_rules(db: DbSession, tenant: ActivityReader) -> list[RuleOut]:
    rows = await db.scalars(
        select(CategoryRule)
        .where(CategoryRule.organization_id == tenant.org_id)
        .order_by(CategoryRule.kind, CategoryRule.name)
    )
    return [RuleOut.model_validate(row) for row in rows]


@categories.post("/rules", status_code=204)
async def set_rule(
    body: RuleIn, request: Request, db: DbSession, tenant: CategoryManager
) -> Response:
    """Put a program or a domain into a category. It applies to past days as well."""
    name = body.name
    if body.category_id is None:
        await db.execute(
            delete(CategoryRule).where(
                CategoryRule.organization_id == tenant.org_id,
                CategoryRule.kind == body.kind,
                CategoryRule.name == name,
            )
        )
    else:
        await _get(db, tenant, body.category_id)
        rules = await service.category_rules(db, tenant.org_id)
        if (body.kind, name) not in rules and len(rules) >= MAX_RULES:
            raise ApiError(409, "too_many_rules", f"At most {MAX_RULES} rules are possible.")
        await db.execute(
            insert(CategoryRule)
            .values(
                id=uuid.uuid4(),
                organization_id=tenant.org_id,
                kind=body.kind,
                name=name,
                category_id=body.category_id,
            )
            .on_conflict_do_update(
                index_elements=["organization_id", "kind", "name"],
                set_={"category_id": body.category_id},
            )
        )
    _record(
        db,
        request,
        tenant,
        "category.rule_changed",
        body.category_id,
        {"name": name, "removed": body.category_id is None},
    )
    return Response(status_code=204)
