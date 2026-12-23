import uuid
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, Query, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import and_, func, or_, select
from sqlalchemy.dialects.postgresql import insert

from app.audit import service as audit
from app.auth.deps import DbSession, TenantContext, tenant_with
from app.core.config import get_settings
from app.core.errors import ApiError, not_found
from app.core.pagination import Page, Pagination
from app.core.ratelimit import Limit, enforce
from app.core.security import new_tenant_token, tenant_of_token
from app.devices import installer, service
from app.devices.models import (
    Device,
    DeviceCredential,
    DeviceEnrollment,
    DeviceEvent,
    DeviceStatus,
    DeviceStatusChange,
    EventKind,
)
from app.devices.schemas import (
    CredentialOut,
    DeviceDetail,
    DeviceEventOut,
    DeviceOut,
    DeviceStatusChangeOut,
    EnrollIn,
    EnrollmentIn,
    EnrollmentOut,
    EnrollmentPreview,
    EnrollmentTokenIn,
    EnrollOut,
    EventsIn,
    EventsOut,
    HeartbeatIn,
    HeartbeatOut,
)
from app.devices.service import CurrentDevice
from app.employees.models import Employee, EmployeeStatus
from app.employees.service import get_employee, visible_to
from app.live import service as live
from app.monitoring import service as monitoring
from app.monitoring.models import ActivityKind, MonitoringPolicy, UsageKind
from app.notifications.service import notify
from app.organizations.models import OrganizationSettings
from app.organizations.permissions import Permission

devices = APIRouter(prefix="/devices", tags=["devices"])
agent = APIRouter(prefix="/devices", tags=["device agent"])

Reader = Annotated[TenantContext, Depends(tenant_with(Permission.DEVICES_READ))]
Manager = Annotated[TenantContext, Depends(tenant_with(Permission.DEVICES_MANAGE))]

# A whole office can share one address while its computers are set up.
ENROLL_PER_IP = Limit("enroll-ip", 200, 600)
RECENT = 50
GOODBYES = {EventKind.AGENT_STOPPED, EventKind.COMPUTER_STOPPING, EventKind.SESSION_ENDING}


# Requests from the agent


@agent.post("/enroll/preview")
async def preview_enrollment(
    body: EnrollmentTokenIn, request: Request, db: DbSession
) -> EnrollmentPreview:
    """What the employee has to read before the computer is linked."""
    await enforce(ENROLL_PER_IP, audit.client_ip(request) or "unknown")
    _, employee, organization = await service.open_enrollment(db, body.token)
    settings = await db.get_one(OrganizationSettings, organization.id)
    lines = monitoring.describe(await monitoring.policy_for(db, employee))
    return EnrollmentPreview(
        organization_name=organization.name,
        employee_name=employee.full_name,
        privacy_contact_email=settings.privacy_contact_email,
        notice_version=monitoring.notice_version(lines),
        data_collected=lines,
    )


@agent.post("/enroll", status_code=201)
async def enroll_device(body: EnrollIn, request: Request, db: DbSession) -> EnrollOut:
    await enforce(ENROLL_PER_IP, audit.client_ip(request) or "unknown")
    enrollment, employee, _ = await service.open_enrollment(db, body.token)
    policy = await monitoring.policy_for(db, employee)
    lines = monitoring.describe(policy)
    if body.accepted_notice_version != monitoring.notice_version(lines):
        raise ApiError(409, "notice_changed", "Read the current notice, then link again.")
    now = datetime.now(UTC)
    device = Device(
        id=uuid.uuid4(),
        organization_id=enrollment.organization_id,
        employee_id=employee.id,
        name=body.name,
        os_version=body.os_version,
        agent_version=body.agent_version,
        notice_version=body.accepted_notice_version,
        accepted_kinds=monitoring.recorded_kinds(policy),
        last_seen_at=now,
    )
    db.add(device)
    await db.flush()
    credential, digest = new_tenant_token(device.organization_id)
    db.add_all(
        [
            DeviceCredential(
                organization_id=device.organization_id, device_id=device.id, token_hash=digest
            ),
            DeviceStatusChange(
                organization_id=device.organization_id,
                device_id=device.id,
                status=DeviceStatus.ONLINE,
                at=now,
            ),
        ]
    )
    enrollment.used_at = now
    audit.record(
        db,
        request,
        "device.enrolled",
        actor_id=employee.user_id,
        org_id=device.organization_id,
        target_type="device",
        target_id=device.id,
        details={"data_collected": lines},
    )
    await db.flush()
    await db.run_sync(
        notify,
        device.organization_id,
        "device_linked",
        {"device": device.name, "employee": employee.full_name},
        key=f"linked:{device.id}",
        about=employee,
    )
    return EnrollOut(
        device_id=device.id,
        credential=credential,
        heartbeat_seconds=int(service.HEARTBEAT.total_seconds()),
    )


@agent.post("/{device_id}/heartbeat")
async def heartbeat(
    body: HeartbeatIn, db: DbSession, current: CurrentDevice, after: BackgroundTasks
) -> HeartbeatOut:
    device = current.device
    now = datetime.now(UTC)
    if not service.is_online(device, now):
        # Recorded when the device returns, because only then is the length of the gap known.
        db.add_all(
            DeviceStatusChange(
                organization_id=device.organization_id, device_id=device.id, status=status, at=at
            )
            for status, at in (
                (DeviceStatus.OFFLINE, device.last_seen_at),
                (DeviceStatus.ONLINE, now),
            )
        )
    before = (service.is_online(device, now), device.doing, device.program, device.website)
    device.last_seen_at = now
    device.stopped = False
    device.clock_skew_seconds = _skew_seconds(body.sent_at, now)
    for field in ("os_version", "agent_version", "pending_events", "lost_events", "last_error"):
        setattr(device, field, getattr(body, field))
    employee = await db.get_one(Employee, device.employee_id)
    policy = await monitoring.policy_for(db, employee)
    lines = monitoring.describe(policy)
    device.notice_waiting = device.notice_version != monitoring.notice_version(lines)
    _set_current(device, policy, body, now)
    if before != (True, device.doing, device.program, device.website):
        # After the commit, so that whoever hears about it finds the new state.
        after.add_task(live.announce, device.organization_id)
    return HeartbeatOut(
        server_time=now,
        heartbeat_seconds=int(service.HEARTBEAT.total_seconds()),
        rotate_credential=now - current.credential.created_at > service.ROTATE_AFTER,
        policy_version=await monitoring.fingerprint(db, employee, now),
    )


def _forget_current(device: Device) -> None:
    device.doing = device.doing_since = device.program = device.website = None


def _set_current(
    device: Device, policy: MonitoringPolicy, body: HeartbeatIn, now: datetime
) -> None:
    """Keep what the device records now, as far as the policy and the accepted notice cover it."""
    allowed = set(monitoring.recorded_kinds(policy)) & set(device.accepted_kinds)
    seen = body.now if "activity" in allowed else None
    _forget_current(device)
    if seen is None:
        return
    device.doing = seen.activity
    device.doing_since = min(seen.since - service.clock_correction(body.sent_at, now), now)
    if seen.activity != ActivityKind.ACTIVE:
        return
    if UsageKind.APPLICATION in allowed:
        device.program = seen.program
    if (
        UsageKind.WEBSITE in allowed
        and seen.website
        and not monitoring.is_excluded(seen.website, policy.excluded_websites)
    ):
        device.website = seen.website


def _skew_seconds(sent_at: datetime, now: datetime) -> int:
    """How far the computer's clock is ahead of ours. Bounded, because a clock can say anything."""
    limit = 2_000_000_000
    return max(-limit, min(limit, round((sent_at - now).total_seconds())))


@agent.post("/{device_id}/events")
async def store_events(
    body: EventsIn, db: DbSession, current: CurrentDevice, after: BackgroundTasks
) -> EventsOut:
    """Store a batch. Sending the same event again changes nothing."""
    device = current.device
    now = datetime.now(UTC)
    correction = service.clock_correction(body.sent_at, now)
    rows = [
        {
            "organization_id": device.organization_id,
            "device_id": device.id,
            "id": event.id,
            "kind": event.kind,
            "occurred_at": min(event.occurred_at - correction, now),
        }
        for event in body.events
    ]
    stored = await db.scalars(
        insert(DeviceEvent).values(rows).on_conflict_do_nothing().returning(DeviceEvent.id)
    )
    count = len(stored.all())
    if count and max(body.events, key=lambda event: event.occurred_at).kind in GOODBYES:
        # The next heartbeat takes this back, also when old events arrive late.
        device.stopped = True
        _forget_current(device)
        after.add_task(live.announce, device.organization_id)
    return EventsOut(stored=count, duplicates=len(rows) - count)


@agent.post("/{device_id}/credentials", status_code=201)
async def rotate_credential(db: DbSession, current: CurrentDevice) -> CredentialOut:
    """Issue a replacement. The old credential works until the new one is used for the first time.

    A lost response therefore cannot lock the device out. An unused replacement is dropped.
    """
    device = current.device
    now = datetime.now(UTC)
    unused = await db.scalars(
        select(DeviceCredential).where(
            DeviceCredential.device_id == device.id,
            DeviceCredential.first_used_at.is_(None),
            DeviceCredential.revoked_at.is_(None),
        )
    )
    for old in unused:
        old.revoked_at = now
    credential, digest = new_tenant_token(device.organization_id)
    db.add(
        DeviceCredential(
            organization_id=device.organization_id, device_id=device.id, token_hash=digest
        )
    )
    return CredentialOut(credential=credential)


# Requests from people


@devices.post("/enrollments", status_code=201)
async def create_enrollment(
    body: EnrollmentIn, request: Request, db: DbSession, tenant: Manager
) -> EnrollmentOut:
    """Create a link that connects one computer. A new link replaces an unused one."""
    employee = await get_employee(db, tenant, body.employee_id, lock=True)
    if employee.status != EmployeeStatus.ACTIVE:
        raise ApiError(409, "employee_inactive", "Activate the employee first.")
    await service.close_enrollments(db, employee.id)
    token, digest = new_tenant_token(tenant.org_id)
    expires_at = datetime.now(UTC) + service.ENROLLMENT_LIFETIME
    db.add(
        DeviceEnrollment(
            organization_id=tenant.org_id,
            employee_id=employee.id,
            created_by=tenant.user.id,
            token_hash=digest,
            expires_at=expires_at,
        )
    )
    audit.record(
        db,
        request,
        "device.enrollment_created",
        actor_id=tenant.user.id,
        org_id=tenant.org_id,
        target_type="employee",
        target_id=employee.id,
    )
    policy = await monitoring.policy_for(db, employee)
    return EnrollmentOut(
        link=_link(token),
        expires_at=expires_at,
        data_collected=monitoring.describe(policy),
        records_activity=policy.record_activity,
        only_scheduled_hours=policy.only_scheduled_hours,
    )


def _link(token: str) -> str:
    # A fragment is never sent to a server, so the secret stays out of access logs.
    origin = get_settings().public_web_url.rstrip("/")
    return f"{origin}/link-computer#token={token}"


@devices.post("/setup-file", response_class=StreamingResponse)
async def setup_file(body: EnrollmentTokenIn, db: DbSession, tenant: Manager) -> StreamingResponse:
    """The agent's installer with an open link inside, so that nobody has to copy the link."""
    # First, because the first request on a server fetches the file, and must not hold a lock then.
    path = await installer.find()
    if tenant_of_token(body.token) != tenant.org_id:
        raise ApiError(400, "invalid_token", "This link is invalid, was used, or has expired.")
    await service.open_enrollment(db, body.token)
    link = _link(body.token)
    return StreamingResponse(
        installer.with_link(path, link),
        media_type="application/vnd.microsoft.portable-executable",
        headers={
            "Content-Length": str(installer.size_with_link(path, link)),
            "Content-Disposition": 'attachment; filename="WorkPulse-setup.exe"',
            "Cache-Control": "no-store",
        },
    )


def _out(device: Device, employee_name: str, now: datetime) -> DeviceOut:
    return DeviceOut(
        id=device.id,
        name=device.name,
        employee_id=device.employee_id,
        employee_name=employee_name,
        os_version=device.os_version,
        agent_version=device.agent_version,
        status=service.status_of(device, now),
        issues=service.issues_of(device),
        last_seen_at=device.last_seen_at,
        enrolled_at=device.enrolled_at,
        revoked_at=device.revoked_at,
    )


@devices.get("")
async def list_devices(
    db: DbSession,
    tenant: Reader,
    page: Pagination,
    search: Annotated[str | None, Query(max_length=100)] = None,
    status: Annotated[str | None, Query(pattern="^(online|offline|revoked|problems)$")] = None,
    employee_id: uuid.UUID | None = None,
) -> Page[DeviceOut]:
    now = datetime.now(UTC)
    query = (
        select(Device, Employee.full_name)
        .join(Employee, Employee.id == Device.employee_id)
        .where(Device.organization_id == tenant.org_id, visible_to(tenant))
    )
    fresh = and_(~Device.stopped, Device.last_seen_at > now - service.OFFLINE_AFTER)
    if status == "revoked":
        query = query.where(Device.revoked_at.is_not(None))
    else:
        query = query.where(Device.revoked_at.is_(None))
        if status == "problems":
            query = query.where(service.has_issues())
        elif status:
            query = query.where(fresh if status == "online" else ~fresh)
    if employee_id:
        query = query.where(Device.employee_id == employee_id)
    if search:
        query = query.where(
            or_(
                Device.name.icontains(search, autoescape=True),
                Employee.full_name.icontains(search, autoescape=True),
            )
        )
    total = await db.scalar(query.with_only_columns(func.count(), maintain_column_froms=True))
    rows = await db.execute(
        query.order_by(Employee.full_name, Device.name, Device.id)
        .offset(page.offset)
        .limit(page.page_size)
    )
    return Page(
        items=[_out(device, name, now) for device, name in rows],
        total=total or 0,
        page=page.page,
        page_size=page.page_size,
    )


async def _visible_device(
    db: DbSession, tenant: TenantContext, device_id: uuid.UUID
) -> tuple[Device, str]:
    row = (
        await db.execute(
            select(Device, Employee.full_name)
            .join(Employee, Employee.id == Device.employee_id)
            .where(
                and_(
                    Device.id == device_id,
                    Device.organization_id == tenant.org_id,
                    visible_to(tenant),
                )
            )
        )
    ).one_or_none()
    if row is None:
        raise not_found("The device")
    return row[0], row[1]


@devices.get("/{device_id}")
async def get_device(device_id: uuid.UUID, db: DbSession, tenant: Reader) -> DeviceDetail:
    device, employee_name = await _visible_device(db, tenant, device_id)
    events = await db.scalars(
        select(DeviceEvent)
        .where(DeviceEvent.device_id == device.id)
        .order_by(DeviceEvent.occurred_at.desc(), DeviceEvent.id)
        .limit(RECENT)
    )
    changes = await db.scalars(
        select(DeviceStatusChange)
        .where(DeviceStatusChange.device_id == device.id)
        .order_by(DeviceStatusChange.at.desc(), DeviceStatusChange.status)
        .limit(RECENT)
    )
    return DeviceDetail(
        **_out(device, employee_name, datetime.now(UTC)).model_dump(),
        events=[DeviceEventOut.model_validate(e) for e in events],
        status_changes=[DeviceStatusChangeOut.model_validate(c) for c in changes],
    )


@devices.post("/{device_id}/revoke")
async def revoke_device(
    device_id: uuid.UUID, request: Request, db: DbSession, tenant: Manager
) -> DeviceOut:
    """End the device's access. Linking the computer again needs a new link."""
    device, employee_name = await _visible_device(db, tenant, device_id)
    if device.revoked_at is None:
        await service.revoke_devices(db, device_id=device.id)
        await db.refresh(device)
        audit.record(
            db,
            request,
            "device.revoked",
            actor_id=tenant.user.id,
            org_id=tenant.org_id,
            target_type="device",
            target_id=device.id,
        )
    return _out(device, employee_name, datetime.now(UTC))
