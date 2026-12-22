import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import ColumnElement, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.deps import DbSession
from app.billing.api_usage import count_request
from app.core.db import set_rls_context
from app.core.errors import ApiError, forbidden
from app.core.ratelimit import Limit, enforce
from app.core.security import hash_token, tenant_of_token
from app.devices.models import Device, DeviceCredential, DeviceEnrollment
from app.devices.schemas import Issue
from app.employees.models import Employee, EmployeeStatus
from app.organizations.models import Organization, OrganizationStatus

ENROLLMENT_LIFETIME = timedelta(hours=24)
HEARTBEAT = timedelta(seconds=60)
# Two heartbeats may get lost before a device counts as offline.
OFFLINE_AFTER = 3 * HEARTBEAT
ROTATE_AFTER = timedelta(days=30)
CLOCK_TOLERANCE = timedelta(minutes=5)
FURTHEST_CLOCK = timedelta(days=365 * 500)
WAITING_EVENTS_LIMIT = 500

DEVICE_CALLS = Limit("device-calls", 120, 60)


async def open_enrollment(
    db: AsyncSession, token: str
) -> tuple[DeviceEnrollment, Employee, Organization]:
    invalid = ApiError(400, "invalid_token", "This link is invalid, was used, or has expired.")
    org_id = tenant_of_token(token)
    if org_id is None:
        raise invalid
    await set_rls_context(db, org_id=org_id)
    row = (
        await db.execute(
            select(DeviceEnrollment, Employee, Organization)
            .join(Employee, Employee.id == DeviceEnrollment.employee_id)
            .join(Organization, Organization.id == DeviceEnrollment.organization_id)
            .where(
                DeviceEnrollment.organization_id == org_id,
                DeviceEnrollment.token_hash == hash_token(token),
                DeviceEnrollment.used_at.is_(None),
                DeviceEnrollment.revoked_at.is_(None),
                DeviceEnrollment.expires_at > datetime.now(UTC),
                Employee.status == EmployeeStatus.ACTIVE,
                Organization.status == OrganizationStatus.ACTIVE,
            )
            .with_for_update(of=DeviceEnrollment)
        )
    ).one_or_none()
    if row is None:
        raise invalid
    return row[0], row[1], row[2]


async def close_enrollments(db: AsyncSession, employee_id: uuid.UUID) -> None:
    await db.execute(
        update(DeviceEnrollment)
        .where(
            DeviceEnrollment.employee_id == employee_id,
            DeviceEnrollment.used_at.is_(None),
            DeviceEnrollment.revoked_at.is_(None),
        )
        .values(revoked_at=datetime.now(UTC))
    )


async def revoke_devices(
    db: AsyncSession, *, employee_id: uuid.UUID | None = None, device_id: uuid.UUID | None = None
) -> None:
    """Refuse these devices from the next request on. Their history stays."""
    condition = Device.id == device_id if device_id else Device.employee_id == employee_id
    await db.execute(
        update(Device)
        .where(condition, Device.revoked_at.is_(None))
        .values(revoked_at=datetime.now(UTC))
    )


@dataclass(frozen=True)
class DeviceContext:
    device: Device
    credential: DeviceCredential


_bearer = HTTPBearer(
    auto_error=False,
    scheme_name="DeviceCredential",
    description="Credential from /devices/enroll",
)


async def current_device(
    device_id: uuid.UUID,
    db: DbSession,
    header: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> DeviceContext:
    """The enrolled device behind a request. Its organization comes only from its credential."""
    unknown = ApiError(401, "invalid_device_credential", "This device is not recognized.")
    org_id = tenant_of_token(header.credentials) if header else None
    if header is None or org_id is None:
        raise unknown
    await set_rls_context(db, org_id=org_id)
    row = (
        await db.execute(
            select(DeviceCredential, Device, Organization)
            .join(Device, Device.id == DeviceCredential.device_id)
            .join(Organization, Organization.id == DeviceCredential.organization_id)
            .where(
                DeviceCredential.organization_id == org_id,
                DeviceCredential.token_hash == hash_token(header.credentials),
                DeviceCredential.revoked_at.is_(None),
            )
            # One request at a time for each device keeps its status history in order.
            .with_for_update(of=Device)
        )
    ).one_or_none()
    if row is None:
        raise unknown
    credential, device, organization = row
    if device.id != device_id:
        raise forbidden("This credential belongs to another device.")
    if device.revoked_at is not None:
        raise ApiError(401, "device_revoked", "This computer is no longer linked.")
    if organization.status != OrganizationStatus.ACTIVE:
        raise ApiError(403, "organization_suspended", "This organization is suspended.")
    await enforce(DEVICE_CALLS, str(device.id))
    count_request(org_id)
    if credential.first_used_at is None:
        # The device holds its new credential for certain, so the previous one can end.
        now = datetime.now(UTC)
        credential.first_used_at = now
        await db.execute(
            update(DeviceCredential)
            .where(
                DeviceCredential.device_id == device.id,
                DeviceCredential.id != credential.id,
                DeviceCredential.revoked_at.is_(None),
            )
            .values(revoked_at=now)
        )
    return DeviceContext(device, credential)


CurrentDevice = Annotated[DeviceContext, Depends(current_device)]


def is_online(device: Device, now: datetime) -> bool:
    return (
        device.revoked_at is None
        and not device.stopped
        and now - device.last_seen_at < OFFLINE_AFTER
    )


def status_of(device: Device, now: datetime) -> Literal["online", "offline", "revoked"]:
    if device.revoked_at is not None:
        return "revoked"
    return "online" if is_online(device, now) else "offline"


def issues_of(device: Device) -> list[Issue]:
    found: list[tuple[Issue, bool]] = [
        ("clock_wrong", abs(device.clock_skew_seconds) > CLOCK_TOLERANCE.total_seconds()),
        ("events_waiting", device.pending_events > WAITING_EVENTS_LIMIT),
        ("events_lost", device.lost_events > 0),
        ("agent_error", device.last_error is not None),
        ("notice_waiting", device.notice_waiting),
    ]
    return [issue for issue, present in found if present and device.revoked_at is None]


def has_issues() -> ColumnElement[bool]:
    """The same rules as ``issues_of``, for a query."""
    return or_(
        func.abs(Device.clock_skew_seconds) > CLOCK_TOLERANCE.total_seconds(),
        Device.pending_events > WAITING_EVENTS_LIMIT,
        Device.lost_events > 0,
        Device.last_error.is_not(None),
        Device.notice_waiting,
    )


def clock_correction(sent_at: datetime, now: datetime) -> timedelta:
    """What to subtract from a device's times. A wrong clock still has the right distances."""
    # Bounded, so that no clock moves a time out of the range of dates.
    ahead = max(-FURTHEST_CLOCK, min(FURTHEST_CLOCK, sent_at - now))
    return ahead if abs(ahead) > CLOCK_TOLERANCE else timedelta()
