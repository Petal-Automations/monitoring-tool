import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import ColumnElement, or_, select, true, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.deps import TenantContext
from app.core.db import set_rls_context
from app.core.errors import ApiError, not_found
from app.core.security import hash_token, tenant_of_token
from app.employees.models import Employee, EmployeeInvitation, EmployeeStatus
from app.organizations.models import Organization, OrganizationSettings, OrganizationStatus
from app.organizations.permissions import Permission
from app.structure.models import Holiday, Location, TeamLead, WorkSchedule, WorkScheduleDay

INVITATION_LIFETIME = timedelta(days=7)


def visible_to(tenant: TenantContext) -> ColumnElement[bool]:
    """Condition that limits employees to those the signed-in person may see.

    Every endpoint that returns data about employees has to use this, also in later modules.
    """
    if Permission.EMPLOYEES_READ_ALL in tenant.permissions:
        return true()
    led_teams = (
        select(TeamLead.team_id)
        .join(Employee, Employee.id == TeamLead.employee_id)
        .where(
            Employee.organization_id == tenant.org_id,
            Employee.user_id == tenant.user.id,
            Employee.status == EmployeeStatus.ACTIVE,
        )
        .correlate(None)
    )
    return Employee.team_id.in_(led_teams)


async def get_employee(
    db: AsyncSession, tenant: TenantContext, employee_id: uuid.UUID, *, lock: bool = False
) -> Employee:
    query = select(Employee).where(
        Employee.id == employee_id,
        Employee.organization_id == tenant.org_id,
        visible_to(tenant),
    )
    employee = await db.scalar(query.with_for_update() if lock else query)
    if employee is None:
        raise not_found("The employee")
    return employee


async def own_employee(db: AsyncSession, tenant: TenantContext) -> Employee:
    employee = await db.scalar(
        select(Employee).where(
            Employee.organization_id == tenant.org_id,
            Employee.user_id == tenant.user.id,
            Employee.status == EmployeeStatus.ACTIVE,
        )
    )
    if employee is None:
        raise ApiError(404, "no_employee_record", "Your account has no employee record here.")
    return employee


async def close_invitations(db: AsyncSession, employee_id: uuid.UUID) -> None:
    await db.execute(
        update(EmployeeInvitation)
        .where(
            EmployeeInvitation.employee_id == employee_id,
            EmployeeInvitation.accepted_at.is_(None),
            EmployeeInvitation.revoked_at.is_(None),
        )
        .values(revoked_at=datetime.now(UTC))
    )


async def open_invitation(
    db: AsyncSession, token: str
) -> tuple[EmployeeInvitation, Employee, Organization]:
    """Find the invitation for an emailed token, and enter its tenant context."""
    invalid = ApiError(400, "invalid_token", "This invitation is invalid or has expired.")
    org_id = tenant_of_token(token)
    if org_id is None:
        raise invalid
    await set_rls_context(db, org_id=org_id)
    row = (
        await db.execute(
            select(EmployeeInvitation, Employee, Organization)
            .join(Employee, Employee.id == EmployeeInvitation.employee_id)
            .join(Organization, Organization.id == EmployeeInvitation.organization_id)
            .where(
                EmployeeInvitation.organization_id == org_id,
                EmployeeInvitation.token_hash == hash_token(token),
                EmployeeInvitation.accepted_at.is_(None),
                EmployeeInvitation.revoked_at.is_(None),
                EmployeeInvitation.expires_at > datetime.now(UTC),
                Employee.status == EmployeeStatus.ACTIVE,
                Organization.status == OrganizationStatus.ACTIVE,
            )
            .with_for_update(of=EmployeeInvitation)
        )
    ).one_or_none()
    if row is None:
        raise invalid
    return row[0], row[1], row[2]


@dataclass(frozen=True)
class WorkPlan:
    """What an employee's working days look like, in their own time zone."""

    timezone: str
    location_name: str | None
    schedule: WorkSchedule
    today: date
    today_hours: WorkScheduleDay | None
    holidays: list[Holiday]

    @property
    def today_holiday(self) -> str | None:
        return next((h.name for h in self.holidays if h.day == self.today), None)


async def work_plan(
    db: AsyncSession, employee: Employee, now: datetime, holiday_limit: int = 5
) -> WorkPlan:
    settings = await db.get_one(OrganizationSettings, employee.organization_id)
    location = await db.get(Location, employee.location_id) if employee.location_id else None
    candidates = (
        await db.scalars(
            select(WorkSchedule).where(
                WorkSchedule.organization_id == employee.organization_id,
                or_(WorkSchedule.id == employee.schedule_id, WorkSchedule.is_default),
            )
        )
    ).all()
    # The employee's own schedule wins over the default.
    chosen = next((s for s in candidates if s.id == employee.schedule_id), candidates[0])
    timezone = location.timezone if location else settings.timezone
    today = now.astimezone(ZoneInfo(timezone)).date()
    holidays = await db.scalars(
        select(Holiday)
        .where(
            Holiday.organization_id == employee.organization_id,
            Holiday.day >= today,
            or_(Holiday.location_id.is_(None), Holiday.location_id == employee.location_id),
        )
        .order_by(Holiday.day)
        .limit(holiday_limit)
    )
    return WorkPlan(
        timezone=timezone,
        location_name=location.name if location else None,
        schedule=chosen,
        today=today,
        today_hours=next((d for d in chosen.days if d.weekday == today.weekday()), None),
        holidays=list(holidays),
    )


def active_employees(
    tenant: TenantContext,
    team_id: uuid.UUID | None,
    department_id: uuid.UUID | None,
    search: str | None = None,
) -> list[ColumnElement[bool]]:
    """Conditions for the active employees that the caller may see."""
    conditions = [
        Employee.organization_id == tenant.org_id,
        Employee.status == EmployeeStatus.ACTIVE,
        visible_to(tenant),
    ]
    if team_id:
        conditions.append(Employee.team_id == team_id)
    if department_id:
        conditions.append(Employee.department_id == department_id)
    if search:
        conditions.append(Employee.full_name.icontains(search, autoescape=True))
    return conditions
