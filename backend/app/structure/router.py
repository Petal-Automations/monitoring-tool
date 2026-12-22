import uuid
from datetime import date
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy import delete, func, select, update

from app.audit import service as audit
from app.auth.deps import DbSession, TenantContext, tenant_with
from app.core.db import Base
from app.core.errors import ApiError, forbidden
from app.core.integrity import delete_or_reject, flush_or_reject
from app.employees.models import Employee, EmployeeStatus
from app.organizations.permissions import Permission
from app.structure.models import (
    Department,
    Holiday,
    Location,
    Team,
    TeamLead,
    WorkSchedule,
)
from app.structure.schemas import (
    DepartmentIn,
    DepartmentOut,
    HolidayIn,
    HolidayOut,
    LocationIn,
    LocationOut,
    LocationPatch,
    ScheduleIn,
    ScheduleOut,
    SchedulePatch,
    TeamIn,
    TeamLeadOut,
    TeamOut,
    TeamPatch,
)
from app.structure.service import owned, set_days

router = APIRouter(tags=["structure"])

# The names of departments and teams are not sensitive, so every member can read them.
Reader = Annotated[TenantContext, Depends(tenant_with(Permission.ORGANIZATION_READ))]
Manager = Annotated[TenantContext, Depends(tenant_with(Permission.STRUCTURE_MANAGE))]

NAME_TAKEN = "That name is already in use."
STILL_USED = "Something still uses this. Move those items first."


def _audit(
    db: DbSession,
    request: Request,
    tenant: TenantContext,
    action: str,
    row_id: uuid.UUID,
    details: dict[str, Any],
) -> None:
    audit.record(
        db,
        request,
        action,
        actor_id=tenant.user.id,
        org_id=tenant.org_id,
        target_type=action.split(".")[0],
        target_id=row_id,
        details=details,
    )


async def _remove(
    db: DbSession, request: Request, tenant: TenantContext, kind: str, row: Base, label: str
) -> Response:
    row_id = row.id  # type: ignore[attr-defined]
    await delete_or_reject(db, row, STILL_USED)
    _audit(db, request, tenant, f"{kind}.deleted", row_id, {"name": label})
    return Response(status_code=204)


# Departments


async def _department_out(db: DbSession, row: Department) -> DepartmentOut:
    count = await db.scalar(
        select(func.count()).where(
            Employee.department_id == row.id, Employee.status == EmployeeStatus.ACTIVE
        )
    )
    return DepartmentOut(id=row.id, name=row.name, employee_count=count or 0)


@router.get("/departments")
async def list_departments(db: DbSession, tenant: Reader) -> list[DepartmentOut]:
    rows = await db.execute(
        select(Department, func.count(Employee.id))
        .outerjoin(
            Employee,
            (Employee.department_id == Department.id) & (Employee.status == EmployeeStatus.ACTIVE),
        )
        .where(Department.organization_id == tenant.org_id)
        .group_by(Department.id)
        .order_by(Department.name)
    )
    return [DepartmentOut(id=d.id, name=d.name, employee_count=n) for d, n in rows]


@router.post("/departments", status_code=201)
async def create_department(
    body: DepartmentIn, request: Request, db: DbSession, tenant: Manager
) -> DepartmentOut:
    row = Department(organization_id=tenant.org_id, name=body.name)
    db.add(row)
    await flush_or_reject(db, NAME_TAKEN)
    _audit(db, request, tenant, "department.created", row.id, {"name": row.name})
    return DepartmentOut(id=row.id, name=row.name, employee_count=0)


@router.patch("/departments/{department_id}")
async def rename_department(
    department_id: uuid.UUID, body: DepartmentIn, request: Request, db: DbSession, tenant: Manager
) -> DepartmentOut:
    row = await owned(db, Department, tenant.org_id, department_id)
    before, row.name = row.name, body.name
    await flush_or_reject(db, NAME_TAKEN)
    details = {"name": {"from": before, "to": body.name}}
    _audit(db, request, tenant, "department.updated", row.id, details)
    return await _department_out(db, row)


@router.delete("/departments/{department_id}", status_code=204)
async def delete_department(
    department_id: uuid.UUID, request: Request, db: DbSession, tenant: Manager
) -> Response:
    row = await owned(db, Department, tenant.org_id, department_id)
    return await _remove(db, request, tenant, "department", row, row.name)


# Locations


@router.get("/locations")
async def list_locations(db: DbSession, tenant: Reader) -> list[LocationOut]:
    rows = await db.scalars(
        select(Location).where(Location.organization_id == tenant.org_id).order_by(Location.name)
    )
    return [LocationOut.model_validate(r) for r in rows]


@router.post("/locations", status_code=201)
async def create_location(
    body: LocationIn, request: Request, db: DbSession, tenant: Manager
) -> LocationOut:
    row = Location(organization_id=tenant.org_id, name=body.name, timezone=body.timezone)
    db.add(row)
    await flush_or_reject(db, NAME_TAKEN)
    _audit(db, request, tenant, "location.created", row.id, body.model_dump())
    return LocationOut.model_validate(row)


@router.patch("/locations/{location_id}")
async def update_location(
    location_id: uuid.UUID, body: LocationPatch, request: Request, db: DbSession, tenant: Manager
) -> LocationOut:
    row = await owned(db, Location, tenant.org_id, location_id)
    details = {}
    for field, value in body.changes().items():
        details[field] = {"from": getattr(row, field), "to": value}
        setattr(row, field, value)
    await flush_or_reject(db, NAME_TAKEN)
    _audit(db, request, tenant, "location.updated", row.id, details)
    return LocationOut.model_validate(row)


@router.delete("/locations/{location_id}", status_code=204)
async def delete_location(
    location_id: uuid.UUID, request: Request, db: DbSession, tenant: Manager
) -> Response:
    row = await owned(db, Location, tenant.org_id, location_id)
    return await _remove(db, request, tenant, "location", row, row.name)


# Teams


async def _teams(
    db: DbSession, tenant: TenantContext, team_id: uuid.UUID | None = None
) -> list[TeamOut]:
    headcount = (
        select(func.count())
        .where(Employee.team_id == Team.id, Employee.status == EmployeeStatus.ACTIVE)
        .correlate(Team)
        .scalar_subquery()
    )
    query = (
        select(Team, Department.name, headcount)
        .outerjoin(Department, Department.id == Team.department_id)
        .where(Team.organization_id == tenant.org_id)
        .order_by(Team.name)
    )
    leads = (
        select(TeamLead.team_id, Employee.id, Employee.full_name)
        .join(Employee, Employee.id == TeamLead.employee_id)
        .where(TeamLead.organization_id == tenant.org_id)
        .order_by(Employee.full_name)
    )
    if team_id:
        query = query.where(Team.id == team_id)
        leads = leads.where(TeamLead.team_id == team_id)
    by_team: dict[uuid.UUID, list[TeamLeadOut]] = {}
    for team, employee_id, name in await db.execute(leads):
        by_team.setdefault(team, []).append(TeamLeadOut(employee_id=employee_id, full_name=name))
    return [
        TeamOut(
            id=team.id,
            name=team.name,
            department_id=team.department_id,
            department_name=department,
            leads=by_team.get(team.id, []),
            employee_count=count,
        )
        for team, department, count in await db.execute(query)
    ]


async def _set_leads(
    db: DbSession, tenant: TenantContext, team: Team, lead_ids: set[uuid.UUID]
) -> None:
    # Naming a lead gives access to employee records, so it needs that access in the first place.
    if Permission.EMPLOYEES_READ_ALL not in tenant.permissions:
        raise forbidden("You need access to every team to choose team leads.")
    await db.execute(delete(TeamLead).where(TeamLead.team_id == team.id))
    db.add_all(
        TeamLead(organization_id=tenant.org_id, team_id=team.id, employee_id=e) for e in lead_ids
    )
    await flush_or_reject(db, NAME_TAKEN)


@router.get("/teams")
async def list_teams(db: DbSession, tenant: Reader) -> list[TeamOut]:
    return await _teams(db, tenant)


@router.post("/teams", status_code=201)
async def create_team(body: TeamIn, request: Request, db: DbSession, tenant: Manager) -> TeamOut:
    row = Team(organization_id=tenant.org_id, name=body.name, department_id=body.department_id)
    db.add(row)
    await flush_or_reject(db, NAME_TAKEN)
    if body.lead_ids:
        await _set_leads(db, tenant, row, body.lead_ids)
    details = {"name": row.name, "leads": sorted(str(i) for i in body.lead_ids)}
    _audit(db, request, tenant, "team.created", row.id, details)
    return (await _teams(db, tenant, row.id))[0]


@router.patch("/teams/{team_id}")
async def update_team(
    team_id: uuid.UUID, body: TeamPatch, request: Request, db: DbSession, tenant: Manager
) -> TeamOut:
    row = await owned(db, Team, tenant.org_id, team_id)
    changes = body.changes()
    leads = changes.pop("lead_ids", None)
    details: dict[str, Any] = {}
    for field, value in changes.items():
        before = getattr(row, field)
        if before != value:
            details[field] = {"from": before and str(before), "to": value and str(value)}
            setattr(row, field, value)
    await flush_or_reject(db, NAME_TAKEN)
    if leads is not None:
        old = set(await db.scalars(select(TeamLead.employee_id).where(TeamLead.team_id == team_id)))
        if old != leads:
            await _set_leads(db, tenant, row, leads)
            details["leads"] = {
                "from": sorted(str(i) for i in old),
                "to": sorted(str(i) for i in leads),
            }
    if details:
        _audit(db, request, tenant, "team.updated", row.id, details)
    return (await _teams(db, tenant, row.id))[0]


@router.delete("/teams/{team_id}", status_code=204)
async def delete_team(
    team_id: uuid.UUID, request: Request, db: DbSession, tenant: Manager
) -> Response:
    row = await owned(db, Team, tenant.org_id, team_id)
    return await _remove(db, request, tenant, "team", row, row.name)


# Work schedules


@router.get("/schedules")
async def list_schedules(db: DbSession, tenant: Reader) -> list[ScheduleOut]:
    rows = await db.scalars(
        select(WorkSchedule)
        .where(WorkSchedule.organization_id == tenant.org_id)
        .order_by(WorkSchedule.is_default.desc(), WorkSchedule.name)
    )
    return [ScheduleOut.model_validate(r) for r in rows]


@router.post("/schedules", status_code=201)
async def create_schedule(
    body: ScheduleIn, request: Request, db: DbSession, tenant: Manager
) -> ScheduleOut:
    row = WorkSchedule(
        id=uuid.uuid4(),
        organization_id=tenant.org_id,
        name=body.name,
        is_default=False,
        grace_minutes=body.grace_minutes,
        days=[],
    )
    set_days(row, body.days)
    db.add(row)
    await flush_or_reject(db, NAME_TAKEN)
    _audit(db, request, tenant, "schedule.created", row.id, {"name": row.name})
    return ScheduleOut.model_validate(row)


@router.patch("/schedules/{schedule_id}")
async def update_schedule(
    schedule_id: uuid.UUID, body: SchedulePatch, request: Request, db: DbSession, tenant: Manager
) -> ScheduleOut:
    row = await owned(db, WorkSchedule, tenant.org_id, schedule_id)
    before = ScheduleOut.model_validate(row).model_dump(mode="json")
    if body.is_default and not row.is_default:
        await db.execute(
            update(WorkSchedule)
            .where(WorkSchedule.organization_id == tenant.org_id, WorkSchedule.is_default)
            .values(is_default=False)
        )
        row.is_default = True
    if body.name is not None:
        row.name = body.name
    if body.grace_minutes is not None:
        row.grace_minutes = body.grace_minutes
    if body.days is not None:
        set_days(row, body.days)
    await flush_or_reject(db, NAME_TAKEN)
    result = ScheduleOut.model_validate(row)
    after = result.model_dump(mode="json")
    # Working hours will limit monitoring, so the log keeps both versions in full.
    details = {k: {"from": before[k], "to": v} for k, v in after.items() if before[k] != v}
    if details:
        _audit(db, request, tenant, "schedule.updated", row.id, details)
    return result


@router.delete("/schedules/{schedule_id}", status_code=204)
async def delete_schedule(
    schedule_id: uuid.UUID, request: Request, db: DbSession, tenant: Manager
) -> Response:
    row = await owned(db, WorkSchedule, tenant.org_id, schedule_id)
    if row.is_default:
        raise ApiError(409, "default_schedule", "Make another schedule the default first.")
    return await _remove(db, request, tenant, "schedule", row, row.name)


# Holidays


async def _holidays(
    db: DbSession, tenant: TenantContext, year: int | None, holiday_id: uuid.UUID | None = None
) -> list[HolidayOut]:
    query = (
        select(Holiday, Location.name)
        .outerjoin(Location, Location.id == Holiday.location_id)
        .where(Holiday.organization_id == tenant.org_id)
        .order_by(Holiday.day, Location.name)
    )
    if year:
        query = query.where(Holiday.day.between(date(year, 1, 1), date(year, 12, 31)))
    if holiday_id:
        query = query.where(Holiday.id == holiday_id)
    return [
        HolidayOut(
            id=h.id, day=h.day, name=h.name, location_id=h.location_id, location_name=location
        )
        for h, location in await db.execute(query)
    ]


@router.get("/holidays")
async def list_holidays(
    db: DbSession, tenant: Reader, year: Annotated[int, Query(ge=2000, le=2100)]
) -> list[HolidayOut]:
    return await _holidays(db, tenant, year)


@router.post("/holidays", status_code=201)
async def create_holiday(
    body: HolidayIn, request: Request, db: DbSession, tenant: Manager
) -> HolidayOut:
    row = Holiday(organization_id=tenant.org_id, **body.model_dump())
    db.add(row)
    await flush_or_reject(db, "There is already a holiday on that day.")
    _audit(db, request, tenant, "holiday.created", row.id, {"name": row.name, "day": str(row.day)})
    return (await _holidays(db, tenant, None, row.id))[0]


@router.delete("/holidays/{holiday_id}", status_code=204)
async def delete_holiday(
    holiday_id: uuid.UUID, request: Request, db: DbSession, tenant: Manager
) -> Response:
    row = await owned(db, Holiday, tenant.org_id, holiday_id)
    return await _remove(db, request, tenant, "holiday", row, f"{row.name}, {row.day}")
