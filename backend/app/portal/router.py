"""The employee's own page. Everything here is limited to the signed-in person's own record."""

import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy import Select, select

from app.ai.service import agreed_provider
from app.attendance import service as attendance
from app.attendance.schemas import AttendanceDay
from app.auth.deps import DbSession, TenantContext, tenant_with
from app.auth.models import User
from app.billing.entitlements import entitlements_of
from app.core.errors import ApiError, not_found
from app.core.pagination import Pagination
from app.core.ratelimit import Limit, enforce
from app.devices.models import Device
from app.devices.schemas import OwnDevice
from app.devices.service import is_online
from app.employees import service
from app.employees.models import Employee
from app.employees.schemas import EmployeeDashboard, HolidayBrief, MonitoringStatus
from app.live.router import add_attendance, people_now
from app.live.schemas import LivePerson
from app.monitoring import service as monitoring
from app.monitoring.models import ActivitySpan, UsageSpan
from app.monitoring.router import build_timeline, recorded
from app.monitoring.schemas import Timeline
from app.organizations.models import OrganizationSettings
from app.organizations.permissions import Permission
from app.portal.schemas import ExportedView, OwnDataExport
from app.screenshots.models import Screenshot, ScreenshotView
from app.screenshots.router import page_of, views_of
from app.screenshots.schemas import OpenIn, OpenOut, ScreenshotDetail, ScreenshotPage
from app.screenshots.service import open_images, out, visible
from app.structure.models import Department, Team, TeamLead
from app.structure.schemas import ScheduleDay

portal = APIRouter(prefix="/employee", tags=["employee portal"])

# An export reads a lot, and nobody needs many of them.
EXPORTS = Limit("own-export", 20, 3600)
MAX_EXPORT_DAYS = 31

Member = Annotated[TenantContext, Depends(tenant_with(Permission.ORGANIZATION_READ))]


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
    policy = await monitoring.policy_for(db, employee)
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
    if not (await entitlements_of(db, tenant.org_id)).has_access:
        explanation = (
            "Your organization has no active subscription, so your activity is not recorded now."
        )
    return MonitoringStatus(
        monitoring_active=linked > 0,
        explanation=explanation,
        data_collected=monitoring.describe(policy) if linked else [],
        ai_provider=await agreed_provider(db, tenant.org_id),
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


@portal.get("/attendance")
async def my_attendance(
    first_day: date, last_day: date, db: DbSession, tenant: Member
) -> list[AttendanceDay]:
    employee = await service.own_employee(db, tenant)
    await attendance.check_range(db, tenant, first_day, last_day)
    days = await attendance.attendance_days(db, [employee], first_day, last_day, datetime.now(UTC))
    return days[employee.id]


@portal.get("/activity")
async def my_activity(day: date, db: DbSession, tenant: Member) -> Timeline:
    """Exactly what a manager sees about this day."""
    return await build_timeline(db, await service.own_employee(db, tenant), day)


@portal.get("/live")
async def my_live_state(db: DbSession, tenant: Member) -> LivePerson:
    """Exactly what a manager sees at this moment."""
    employee = await service.own_employee(db, tenant)
    now = datetime.now(UTC)
    people = await people_now(db, now, [Employee.id == employee.id])
    await add_attendance(db, now, people)
    return people[0]


@portal.get("/export")
async def export_my_data(
    first_day: date, last_day: date, db: DbSession, tenant: Member
) -> OwnDataExport:
    """Everything that was recorded about the caller in this time, except the images themselves."""
    employee = await service.own_employee(db, tenant)
    zone = await attendance.check_range(db, tenant, first_day, last_day)
    if (last_day - first_day).days >= MAX_EXPORT_DAYS:
        raise ApiError(422, "invalid_range", f"Choose at most {MAX_EXPORT_DAYS} days.")
    await enforce(EXPORTS, str(tenant.user.id))
    now = datetime.now(UTC)
    midnight = datetime.min.time()
    begins = datetime.combine(first_day, midnight, zone)
    ends = datetime.combine(last_day + timedelta(days=1), midnight, zone)
    days = await attendance.attendance_days(db, [employee], first_day, last_day, now)
    shots = await db.execute(
        _own_screenshots(employee)
        .where(Screenshot.taken_at >= begins, Screenshot.taken_at < ends)
        .order_by(Screenshot.taken_at, Screenshot.id)
    )
    views = await db.execute(
        select(ScreenshotView.screenshot_id, User.full_name, ScreenshotView.viewed_at)
        .outerjoin(User, User.id == ScreenshotView.user_id)
        .where(
            ScreenshotView.employee_id == employee.id,
            ScreenshotView.viewed_at >= begins,
            ScreenshotView.viewed_at < ends,
        )
        .order_by(ScreenshotView.viewed_at)
    )
    return OwnDataExport(
        exported_at=now,
        full_name=employee.full_name,
        work_email=employee.work_email,
        employee_code=employee.employee_code,
        first_day=first_day,
        last_day=last_day,
        timezone=zone.key,
        devices=await my_devices(db, tenant),
        attendance=days[employee.id],
        activity=await recorded(db, employee, ActivitySpan, begins, ends),
        usage=await recorded(db, employee, UsageSpan, begins, ends),
        screenshots=[out(*row) for row in shots],
        screenshot_views=[
            ExportedView(screenshot_id=shot, viewer_name=name, viewed_at=at)
            for shot, name, at in views
        ],
    )


def _own_screenshots(employee: Employee) -> Select[Screenshot, str, str]:
    return (
        select(Screenshot, Employee.full_name, Device.name)
        .join(Employee, Employee.id == Screenshot.employee_id)
        .join(Device, Device.id == Screenshot.device_id)
        .where(Screenshot.employee_id == employee.id, visible(datetime.now(UTC)))
    )


@portal.get("/screenshots")
async def my_screenshots(
    first_day: date, last_day: date, db: DbSession, tenant: Member, page: Pagination
) -> ScreenshotPage:
    query = _own_screenshots(await service.own_employee(db, tenant))
    return await page_of(db, tenant, query, (first_day, last_day), page)


@portal.get("/screenshots/{screenshot_id}")
async def my_screenshot(
    screenshot_id: uuid.UUID, db: DbSession, tenant: Member
) -> ScreenshotDetail:
    """One of the caller's own images, and who has looked at it."""
    query = _own_screenshots(await service.own_employee(db, tenant))
    row = (await db.execute(query.where(Screenshot.id == screenshot_id))).one_or_none()
    if row is None:
        raise not_found("The screenshot")
    return ScreenshotDetail(**out(*row).model_dump(), views=await views_of(db, screenshot_id))


@portal.post("/screenshots/open")
async def open_my_screenshots(body: OpenIn, db: DbSession, tenant: Member) -> OpenOut:
    employee = await service.own_employee(db, tenant)
    query = _own_screenshots(employee).where(Screenshot.id.in_(body.ids))
    found = [row[0] for row in await db.execute(query)]
    if len(found) != len(set(body.ids)):
        raise not_found("A screenshot")
    return await open_images(db, found, tenant.user.id)
