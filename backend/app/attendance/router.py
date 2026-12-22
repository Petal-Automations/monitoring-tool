import uuid
from datetime import UTC, date, datetime
from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy import ColumnElement, func, select

from app.attendance import service
from app.attendance.calculation import DAY, day_start
from app.attendance.models import AttendanceAdjustment, LeaveRecord
from app.attendance.schemas import (
    AdjustmentIn,
    AttendanceDay,
    AttendanceSummary,
    LeaveIn,
    LeaveOut,
)
from app.audit import service as audit
from app.auth.deps import DbSession, TenantContext, tenant_with
from app.core.errors import ApiError, not_found
from app.core.pagination import Page, Pagination
from app.employees.models import Employee, EmployeeStatus
from app.employees.service import get_employee, visible_to, work_plan
from app.monitoring.service import hours_of
from app.organizations.permissions import Permission

attendance = APIRouter(prefix="/attendance", tags=["attendance"])
leave = APIRouter(prefix="/leave", tags=["leave"])

Reader = Annotated[TenantContext, Depends(tenant_with(Permission.ATTENDANCE_READ))]
Manager = Annotated[TenantContext, Depends(tenant_with(Permission.ATTENDANCE_MANAGE))]


def _listed(
    tenant: TenantContext, team_id: uuid.UUID | None, department_id: uuid.UUID | None
) -> list[ColumnElement[bool]]:
    conditions = [
        Employee.organization_id == tenant.org_id,
        Employee.status == EmployeeStatus.ACTIVE,
        visible_to(tenant),
    ]
    if team_id:
        conditions.append(Employee.team_id == team_id)
    if department_id:
        conditions.append(Employee.department_id == department_id)
    return conditions


@attendance.get("")
async def list_attendance(
    day: date,
    db: DbSession,
    tenant: Reader,
    page: Pagination,
    search: Annotated[str | None, Query(max_length=100)] = None,
    team_id: uuid.UUID | None = None,
    department_id: uuid.UUID | None = None,
) -> Page[AttendanceDay]:
    """One day of every active employee."""
    query = select(Employee).where(*_listed(tenant, team_id, department_id))
    if search:
        query = query.where(Employee.full_name.icontains(search, autoescape=True))
    total = await db.scalar(query.with_only_columns(func.count(), maintain_column_froms=True))
    people = (
        await db.scalars(
            query.order_by(Employee.full_name, Employee.id)
            .offset(page.offset)
            .limit(page.page_size)
        )
    ).all()
    days = await service.attendance_days(db, people, day, day, datetime.now(UTC))
    return Page(
        items=[days[p.id][0] for p in people],
        total=total or 0,
        page=page.page,
        page_size=page.page_size,
    )


@attendance.get("/summary")
async def attendance_summary(
    day: date,
    db: DbSession,
    tenant: Reader,
    team_id: uuid.UUID | None = None,
    department_id: uuid.UUID | None = None,
) -> AttendanceSummary:
    """How many employees have each status. ``late`` counts people who are also present."""
    people = (
        await db.scalars(select(Employee).where(*_listed(tenant, team_id, department_id)))
    ).all()
    counts = AttendanceSummary(day=day)
    days = await service.attendance_days(db, people, day, day, datetime.now(UTC))
    for (entry,) in days.values():
        setattr(counts, entry.status, getattr(counts, entry.status) + 1)
        counts.late += entry.late_seconds > 0
    return counts


@attendance.get("/{employee_id}")
async def employee_attendance(
    employee_id: uuid.UUID, first_day: date, last_day: date, db: DbSession, tenant: Reader
) -> list[AttendanceDay]:
    employee = await get_employee(db, tenant, employee_id)
    await service.check_range(db, tenant, first_day, last_day)
    days = await service.attendance_days(db, [employee], first_day, last_day, datetime.now(UTC))
    return days[employee.id]


@attendance.post("/adjustments", status_code=201)
async def adjust(
    body: AdjustmentIn, request: Request, db: DbSession, tenant: Manager
) -> AttendanceDay:
    """Correct the first and last time of a day. The measured data stays as it is."""
    employee = await get_employee(db, tenant, body.employee_id, lock=True)
    now = datetime.now(UTC)
    plan = await work_plan(db, employee, now)
    zone, hours = ZoneInfo(plan.timezone), hours_of(plan.schedule)
    begins, ends = day_start(body.day, hours, zone), day_start(body.day + DAY, hours, zone)
    if not begins <= body.first_in < body.last_out <= min(ends, now):
        raise ApiError(
            422,
            "invalid_times",
            f"This working day runs from {begins.astimezone(zone):%d %b %H:%M} to "
            f"{ends.astimezone(zone):%d %b %H:%M}. Both times must be in it, in order and past.",
        )
    before = (await service.attendance_days(db, [employee], body.day, body.day, now))[employee.id][
        0
    ]
    db.add(
        AttendanceAdjustment(
            organization_id=tenant.org_id, created_by=tenant.user.id, **body.model_dump()
        )
    )
    audit.record(
        db,
        request,
        "attendance.adjusted",
        actor_id=tenant.user.id,
        org_id=tenant.org_id,
        target_type="employee",
        target_id=employee.id,
        details={
            "day": body.day.isoformat(),
            **{
                field: {
                    "from": old.isoformat() if (old := getattr(before, field)) else None,
                    "to": getattr(body, field).isoformat(),
                }
                for field in ("first_in", "last_out")
            },
        },
    )
    await db.flush()
    return await service.one_day(db, employee, body.day, now)


@leave.get("")
async def list_leave(
    first_day: date, last_day: date, db: DbSession, tenant: Reader, page: Pagination
) -> Page[LeaveOut]:
    """Leave that touches the range."""
    await service.check_range(db, tenant, first_day, last_day)
    query = (
        select(LeaveRecord, Employee.full_name)
        .join(Employee, Employee.id == LeaveRecord.employee_id)
        .where(
            LeaveRecord.organization_id == tenant.org_id,
            LeaveRecord.first_day <= last_day,
            LeaveRecord.last_day >= first_day,
            visible_to(tenant),
        )
    )
    total = await db.scalar(query.with_only_columns(func.count(), maintain_column_froms=True))
    rows = await db.execute(
        query.order_by(LeaveRecord.first_day, Employee.full_name, LeaveRecord.id)
        .offset(page.offset)
        .limit(page.page_size)
    )
    return Page(
        items=[_leave_out(record, name) for record, name in rows],
        total=total or 0,
        page=page.page,
        page_size=page.page_size,
    )


def _leave_out(record: LeaveRecord, name: str) -> LeaveOut:
    return LeaveOut(
        id=record.id,
        employee_id=record.employee_id,
        employee_name=name,
        first_day=record.first_day,
        last_day=record.last_day,
        kind="paid" if record.kind == "paid" else "unpaid",
    )


@leave.post("", status_code=201)
async def add_leave(body: LeaveIn, request: Request, db: DbSession, tenant: Manager) -> LeaveOut:
    # The lock makes the check for overlapping leave safe against a parallel request.
    employee = await get_employee(db, tenant, body.employee_id, lock=True)
    overlapping = await db.scalar(
        select(LeaveRecord.id).where(
            LeaveRecord.employee_id == employee.id,
            LeaveRecord.first_day <= body.last_day,
            LeaveRecord.last_day >= body.first_day,
        )
    )
    if overlapping:
        raise ApiError(409, "already_exists", "There is already leave on some of these days.")
    record = LeaveRecord(
        id=uuid.uuid4(),
        organization_id=tenant.org_id,
        created_by=tenant.user.id,
        **body.model_dump(),
    )
    db.add(record)
    _audit_leave(db, request, tenant, "leave.created", record)
    await db.flush()
    return _leave_out(record, employee.full_name)


@leave.delete("/{leave_id}", status_code=204)
async def delete_leave(
    leave_id: uuid.UUID, request: Request, db: DbSession, tenant: Manager
) -> Response:
    record = await db.scalar(
        select(LeaveRecord)
        .join(Employee, Employee.id == LeaveRecord.employee_id)
        .where(
            LeaveRecord.id == leave_id,
            LeaveRecord.organization_id == tenant.org_id,
            visible_to(tenant),
        )
    )
    if record is None:
        raise not_found("The leave")
    await db.delete(record)
    _audit_leave(db, request, tenant, "leave.deleted", record)
    return Response(status_code=204)


def _audit_leave(
    db: DbSession, request: Request, tenant: TenantContext, action: str, record: LeaveRecord
) -> None:
    audit.record(
        db,
        request,
        action,
        actor_id=tenant.user.id,
        org_id=tenant.org_id,
        target_type="employee",
        target_id=record.employee_id,
        details={
            "first_day": record.first_day.isoformat(),
            "last_day": record.last_day.isoformat(),
        },
    )
