import uuid
from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy import Select, case, func, or_, select

from app.audit import service as audit
from app.auth.deps import DbSession, TenantContext, tenant_with
from app.auth.models import User
from app.auth.router import TOKEN_PER_IP
from app.auth.schemas import MessageOut
from app.auth.service import revoke_sessions
from app.core.db import set_rls_context
from app.core.errors import ApiError, forbidden
from app.core.integrity import flush_or_reject
from app.core.pagination import Page, Pagination
from app.core.ratelimit import Limit, enforce
from app.core.security import hash_password
from app.devices.models import Device
from app.devices.schemas import OwnDevice
from app.devices.service import DATA_COLLECTED, close_enrollments, is_online, revoke_devices
from app.employees import service
from app.employees.models import Employee, EmployeeInvitation, EmployeeStatus
from app.employees.schemas import (
    AcceptInvitationIn,
    EmployeeDashboard,
    EmployeeIn,
    EmployeeOut,
    EmployeePatch,
    EmployeeSort,
    HolidayBrief,
    InvitationIn,
    InvitationOut,
    InvitationPreview,
    InvitationTokenIn,
    MonitoringStatus,
)
from app.notifications.queue import enqueue_invitation
from app.organizations.models import OrganizationMembership, OrganizationSettings
from app.organizations.permissions import OWNER_ROLE, Permission
from app.organizations.service import (
    assert_can_change_member,
    assert_can_grant,
    get_membership,
    get_role,
)
from app.structure.models import Department, Location, Team, TeamLead, WorkSchedule
from app.structure.schemas import ScheduleDay

employees = APIRouter(prefix="/employees", tags=["employees"])
invitations = APIRouter(prefix="/invitations", tags=["invitations"])
portal = APIRouter(prefix="/employee", tags=["employee portal"])

Reader = Annotated[TenantContext, Depends(tenant_with(Permission.EMPLOYEES_READ))]
Member = Annotated[TenantContext, Depends(tenant_with(Permission.ORGANIZATION_READ))]
Inviter = Annotated[TenantContext, Depends(tenant_with(Permission.MEMBERS_INVITE))]


async def _manager(
    tenant: Annotated[TenantContext, Depends(tenant_with(Permission.EMPLOYEES_MANAGE))],
) -> TenantContext:
    # Someone limited to their own teams could otherwise move any employee into one of them.
    if Permission.EMPLOYEES_READ_ALL not in tenant.permissions:
        raise forbidden("You need access to every team to change employees.")
    return tenant


Manager = Annotated[TenantContext, Depends(_manager)]

INVITES_PER_ORG = Limit("invites-org", 200, 3600)
DUPLICATE = "Another employee already has that email address or employee code."


def _employee_query(tenant: TenantContext) -> Select[*tuple[Any, ...]]:
    invitation = (
        select(func.max(EmployeeInvitation.expires_at))
        .where(
            EmployeeInvitation.employee_id == Employee.id,
            EmployeeInvitation.accepted_at.is_(None),
            EmployeeInvitation.revoked_at.is_(None),
        )
        .correlate(Employee)
        .scalar_subquery()
    )
    access = case(
        (Employee.user_id.is_not(None), "active"),
        (invitation > func.now(), "invited"),
        (invitation.is_not(None), "invitation_expired"),
        else_="none",
    )
    query: Select[*tuple[Any, ...]] = (
        select(
            Employee,
            Department.name,
            Team.name,
            Location.name,
            WorkSchedule.name,
            access,
        )
        .outerjoin(Department, Department.id == Employee.department_id)
        .outerjoin(Team, Team.id == Employee.team_id)
        .outerjoin(Location, Location.id == Employee.location_id)
        .outerjoin(WorkSchedule, WorkSchedule.id == Employee.schedule_id)
        .where(Employee.organization_id == tenant.org_id, service.visible_to(tenant))
    )
    return query


def _out(row: Any) -> EmployeeOut:
    employee, department, team, location, schedule, access = row
    return EmployeeOut(
        id=employee.id,
        full_name=employee.full_name,
        work_email=employee.work_email,
        employee_code=employee.employee_code,
        job_title=employee.job_title,
        department_id=employee.department_id,
        department_name=department,
        team_id=employee.team_id,
        team_name=team,
        location_id=employee.location_id,
        location_name=location,
        schedule_id=employee.schedule_id,
        schedule_name=schedule,
        hired_on=employee.hired_on,
        status=employee.status,
        access=access,
    )


async def _load(db: DbSession, tenant: TenantContext, employee_id: uuid.UUID) -> EmployeeOut:
    await service.get_employee(db, tenant, employee_id)
    row = (await db.execute(_employee_query(tenant).where(Employee.id == employee_id))).one()
    return _out(row)


@employees.get("")
async def list_employees(
    db: DbSession,
    tenant: Reader,
    page: Pagination,
    search: Annotated[str | None, Query(max_length=100)] = None,
    department_id: uuid.UUID | None = None,
    team_id: uuid.UUID | None = None,
    status: EmployeeStatus = EmployeeStatus.ACTIVE,
    sort: EmployeeSort = "full_name",
) -> Page[EmployeeOut]:
    query = _employee_query(tenant).where(Employee.status == status)
    if search:
        query = query.where(
            or_(
                Employee.full_name.icontains(search, autoescape=True),
                Employee.work_email.icontains(search, autoescape=True),
                Employee.employee_code.icontains(search, autoescape=True),
            )
        )
    if department_id:
        query = query.where(Employee.department_id == department_id)
    if team_id:
        query = query.where(Employee.team_id == team_id)
    total = await db.scalar(query.with_only_columns(func.count(), maintain_column_froms=True))
    column = getattr(Employee, sort.removeprefix("-"))
    order = column.desc() if sort.startswith("-") else column.asc()
    rows = await db.execute(
        query.order_by(order.nulls_last(), Employee.id).offset(page.offset).limit(page.page_size)
    )
    return Page(
        items=[_out(row) for row in rows],
        total=total or 0,
        page=page.page,
        page_size=page.page_size,
    )


@employees.post("", status_code=201)
async def create_employee(
    body: EmployeeIn, request: Request, db: DbSession, tenant: Manager
) -> EmployeeOut:
    employee = Employee(
        organization_id=tenant.org_id, status=EmployeeStatus.ACTIVE, **body.model_dump()
    )
    db.add(employee)
    await flush_or_reject(db, DUPLICATE)
    audit.record(
        db,
        request,
        "employee.created",
        actor_id=tenant.user.id,
        org_id=tenant.org_id,
        target_type="employee",
        target_id=employee.id,
    )
    return await _load(db, tenant, employee.id)


@employees.get("/{employee_id}")
async def get_employee(employee_id: uuid.UUID, db: DbSession, tenant: Reader) -> EmployeeOut:
    return await _load(db, tenant, employee_id)


@employees.patch("/{employee_id}")
async def update_employee(
    employee_id: uuid.UUID, body: EmployeePatch, request: Request, db: DbSession, tenant: Manager
) -> EmployeeOut:
    employee = await service.get_employee(db, tenant, employee_id, lock=True)
    changed = [f for f, value in body.changes().items() if getattr(employee, f) != value]
    for field in changed:
        setattr(employee, field, getattr(body, field))
    await flush_or_reject(db, DUPLICATE)
    if "work_email" in changed:
        # An open invitation went to the old address.
        await service.close_invitations(db, employee.id)
    if changed:
        # The log is permanent, so it names the changed fields without the personal data in them.
        audit.record(
            db,
            request,
            "employee.updated",
            actor_id=tenant.user.id,
            org_id=tenant.org_id,
            target_type="employee",
            target_id=employee.id,
            details={"fields": sorted(changed)},
        )
        await db.flush()
    return await _load(db, tenant, employee.id)


@employees.delete("/{employee_id}", status_code=204)
async def deactivate_employee(
    employee_id: uuid.UUID, request: Request, db: DbSession, tenant: Manager
) -> Response:
    """End an employee's access and keep their records."""
    employee = await service.get_employee(db, tenant, employee_id, lock=True)
    if employee.user_id is not None:
        membership_id = await db.scalar(
            select(OrganizationMembership.id).where(
                OrganizationMembership.organization_id == tenant.org_id,
                OrganizationMembership.user_id == employee.user_id,
            )
        )
        if membership_id is not None:
            membership, role = await get_membership(db, tenant, membership_id)
            await assert_can_change_member(db, tenant, role)
            await db.delete(membership)
        employee.user_id = None
    await service.close_invitations(db, employee.id)
    await close_enrollments(db, employee.id)
    await revoke_devices(db, employee_id=employee.id)
    employee.status = EmployeeStatus.INACTIVE
    audit.record(
        db,
        request,
        "employee.deactivated",
        actor_id=tenant.user.id,
        org_id=tenant.org_id,
        target_type="employee",
        target_id=employee.id,
    )
    return Response(status_code=204)


# Invitations


@employees.post("/invitations", status_code=201)
async def invite_employee(
    body: InvitationIn, request: Request, db: DbSession, tenant: Inviter
) -> InvitationOut:
    """Invite an employee to sign in. A new invitation replaces an open one."""
    await enforce(INVITES_PER_ORG, str(tenant.org_id))
    employee = await service.get_employee(db, tenant, body.employee_id, lock=True)
    if employee.status != EmployeeStatus.ACTIVE:
        raise ApiError(409, "employee_inactive", "Activate the employee first.")
    if employee.user_id is not None:
        raise ApiError(409, "already_joined", "This employee can already sign in.")
    role = await get_role(db, tenant, body.role_id)
    assert_can_grant(tenant, role.effective_permissions)
    if role.key == OWNER_ROLE and not tenant.is_owner:
        raise forbidden("Only an owner can invite another owner.")
    await service.close_invitations(db, employee.id)
    invitation = EmployeeInvitation(
        id=uuid.uuid4(),
        organization_id=tenant.org_id,
        employee_id=employee.id,
        role_id=role.id,
        email=employee.work_email,
        invited_by=tenant.user.id,
        expires_at=datetime.now(UTC) + service.INVITATION_LIFETIME,
    )
    db.add(invitation)
    audit.record(
        db,
        request,
        "employee.invited",
        actor_id=tenant.user.id,
        org_id=tenant.org_id,
        target_type="employee",
        target_id=employee.id,
        details={"role": role.key},
    )
    result = InvitationOut(
        id=invitation.id,
        employee_id=employee.id,
        email=invitation.email,
        role_name=role.name,
        expires_at=invitation.expires_at,
    )
    await db.commit()  # the worker reads the invitation
    await enqueue_invitation(tenant.org_id, invitation.id)
    return result


async def _account(db: DbSession, email: str) -> User | None:
    account: User | None = await db.scalar(
        select(User).where(User.email == email).with_for_update()
    )
    return account


@invitations.post("/preview")
async def preview_invitation(
    body: InvitationTokenIn, request: Request, db: DbSession
) -> InvitationPreview:
    await enforce(TOKEN_PER_IP, audit.client_ip(request) or "unknown")
    invitation, employee, organization = await service.open_invitation(db, body.token)
    account = await _account(db, invitation.email)
    return InvitationPreview(
        organization_name=organization.name,
        email=invitation.email,
        full_name=employee.full_name,
        has_account=account is not None and account.email_verified_at is not None,
    )


@invitations.post("/accept")
async def accept_invitation(
    body: AcceptInvitationIn, request: Request, db: DbSession
) -> MessageOut:
    """Join the organization. The emailed token proves control of the invited address."""
    await enforce(TOKEN_PER_IP, audit.client_ip(request) or "unknown")
    invitation, employee, _ = await service.open_invitation(db, body.token)
    now = datetime.now(UTC)
    user = await _account(db, invitation.email)
    if user is not None and user.disabled_at is not None:
        raise ApiError(403, "account_disabled", "This account is disabled.")
    if user is None or user.email_verified_at is None:
        if body.password is None:
            raise ApiError(422, "password_required", "Choose a password.")
        password_hash = await hash_password(body.password)
        if user is None:
            user = User(
                id=uuid.uuid4(),
                email=invitation.email,
                full_name=employee.full_name,
                password_hash=password_hash,
            )
            db.add(user)
        else:
            # Someone registered this address without proving that it is theirs, so their password
            # must not survive.
            user.password_hash = password_hash
            user.full_name = employee.full_name
            await revoke_sessions(db, user.id, "account_claimed")
        user.email_verified_at = now
        await flush_or_reject(db, "This address was just registered. Open the link again.")

    await set_rls_context(db, user_id=user.id)
    member = await db.scalar(
        select(OrganizationMembership.id).where(
            OrganizationMembership.organization_id == invitation.organization_id,
            OrganizationMembership.user_id == user.id,
        )
    )
    if member is None:  # an existing member keeps the role they have
        db.add(
            OrganizationMembership(
                organization_id=invitation.organization_id,
                user_id=user.id,
                role_id=invitation.role_id,
            )
        )
    employee.user_id = user.id
    invitation.accepted_at = now
    await flush_or_reject(db, "Your account already has an employee record here.")
    audit.record(
        db,
        request,
        "employee.joined",
        actor_id=user.id,
        org_id=invitation.organization_id,
        target_type="employee",
        target_id=employee.id,
    )
    return MessageOut(message="You have joined. Sign in to continue.")


# Employee portal


@portal.get("/dashboard")
async def my_dashboard(db: DbSession, tenant: Member) -> EmployeeDashboard:
    employee = await service.own_employee(db, tenant)
    plan = await service.work_plan(db, employee, datetime.now(UTC))
    department = (
        await db.get(Department, employee.department_id) if employee.department_id else None
    )
    team = await db.get(Team, employee.team_id) if employee.team_id else None
    leads = await db.scalars(
        select(Employee.full_name)
        .join(TeamLead, TeamLead.employee_id == Employee.id)
        .where(TeamLead.team_id == employee.team_id, Employee.id != employee.id)
        .order_by(Employee.full_name)
    )
    return EmployeeDashboard(
        full_name=employee.full_name,
        work_email=employee.work_email,
        employee_code=employee.employee_code,
        job_title=employee.job_title,
        department_name=department.name if department else None,
        team_name=team.name if team else None,
        team_leads=list(leads),
        location_name=plan.location_name,
        timezone=plan.timezone,
        schedule_name=plan.schedule.name,
        schedule_days=[ScheduleDay.model_validate(d) for d in plan.schedule.days],
        today=plan.today,
        today_hours=ScheduleDay.model_validate(plan.today_hours) if plan.today_hours else None,
        today_holiday=plan.today_holiday,
        upcoming_holidays=[HolidayBrief(day=h.day, name=h.name) for h in plan.holidays],
    )


@portal.get("/monitoring-status")
async def my_monitoring_status(db: DbSession, tenant: Member) -> MonitoringStatus:
    employee = await service.own_employee(db, tenant)
    settings = await db.get_one(OrganizationSettings, tenant.org_id)
    linked = len(await _own_devices(db, employee))
    if linked:
        explanation = (
            "Your computer is linked and reports the items below."
            if linked == 1
            else f"{linked} of your computers are linked and report the items below."
        )
    else:
        explanation = (
            "No computer is linked to your record, so nothing about your work is recorded."
        )
    return MonitoringStatus(
        monitoring_active=linked > 0,
        explanation=explanation,
        data_collected=DATA_COLLECTED if linked else [],
        privacy_contact_email=settings.privacy_contact_email,
    )


async def _own_devices(db: DbSession, employee: Employee) -> list[Device]:
    return list(
        await db.scalars(
            select(Device)
            .where(Device.employee_id == employee.id, Device.revoked_at.is_(None))
            .order_by(Device.name, Device.id)
        )
    )


@portal.get("/devices")
async def my_devices(db: DbSession, tenant: Member) -> list[OwnDevice]:
    employee = await service.own_employee(db, tenant)
    now = datetime.now(UTC)
    return [
        OwnDevice(
            name=device.name,
            status="online" if is_online(device, now) else "offline",
            last_seen_at=device.last_seen_at,
            enrolled_at=device.enrolled_at,
            agent_version=device.agent_version,
        )
        for device in await _own_devices(db, employee)
    ]
