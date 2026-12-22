import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy import Select, func, select

from app.attendance.service import check_range
from app.audit import service as audit
from app.auth.deps import DbSession, TenantContext, tenant_with
from app.auth.models import User
from app.billing.entitlements import entitlements_of
from app.core.errors import not_found
from app.core.integrity import flush_or_reject
from app.core.pagination import PageParams, Pagination
from app.core.storage import get_storage, is_configured, unavailable
from app.devices.models import Device
from app.devices.service import CurrentDevice, clock_correction
from app.employees.models import Employee
from app.employees.service import visible_to
from app.monitoring import service as monitoring
from app.monitoring.models import UsageKind
from app.organizations.permissions import Permission
from app.screenshots import service
from app.screenshots.models import Screenshot, ScreenshotStatus, ScreenshotView
from app.screenshots.schemas import (
    OpenIn,
    OpenOut,
    ScreenshotDetail,
    ScreenshotIn,
    ScreenshotPage,
    StoredOut,
    UploadOut,
    ViewOut,
)

screenshots = APIRouter(prefix="/screenshots", tags=["screenshots"])
agent = APIRouter(prefix="/devices", tags=["device agent"])

Reader = Annotated[TenantContext, Depends(tenant_with(Permission.SCREENSHOTS_READ))]
Deleter = Annotated[TenantContext, Depends(tenant_with(Permission.SCREENSHOTS_DELETE))]


# Requests from the agent


@agent.post("/{device_id}/screenshots")
async def authorize_upload(body: ScreenshotIn, db: DbSession, current: CurrentDevice) -> UploadOut:
    """Allow one upload of exactly this image, if the policy and the employee's acceptance do."""
    if not is_configured():
        raise unavailable()
    device = current.device
    now = datetime.now(UTC)
    known = await _own(db, device, body.id)
    if known and known.status == ScreenshotStatus.STORED:
        return UploadOut(status="stored")
    employee = await db.get_one(Employee, device.employee_id)
    policy = await monitoring.policy_for(db, employee)
    allowed = set(monitoring.recorded_kinds(policy)) & set(device.accepted_kinds)
    taken_at = min(body.taken_at - clock_correction(body.sent_at, now), now)
    expires_at = service.expiry(taken_at, policy.screenshot_keep_days)
    plan = await entitlements_of(db, device.organization_id)
    unpaid = plan.ended_at is not None and taken_at >= plan.ended_at
    full = await service.storage_is_full(db, device.organization_id, plan.storage_bytes)
    if monitoring.SCREENSHOT not in allowed or expires_at <= now or unpaid or full:
        return UploadOut(status="discard")
    if known is None:
        known = Screenshot(
            id=body.id,
            organization_id=device.organization_id,
            device_id=device.id,
            employee_id=employee.id,
            policy_id=policy.id,
            taken_at=taken_at,
            program=body.program if UsageKind.APPLICATION in allowed else None,
            storage_key=service.key_for(device.organization_id, employee.id, taken_at),
            sha256=bytes.fromhex(body.sha256),
            size_bytes=body.size_bytes,
            width=body.width,
            height=body.height,
            status=ScreenshotStatus.WAITING,
            expires_at=expires_at,
        )
        db.add(known)
        await flush_or_reject(db, "This image ID is already in use.")
    # The first description counts, so a repeated request cannot exchange the image.
    signed = get_storage().sign_upload(
        known.storage_key,
        content_type=service.CONTENT_TYPE,
        size=known.size_bytes,
        sha256=known.sha256,
        seconds=service.UPLOAD_SECONDS,
    )
    return UploadOut(status="upload", url=signed.url, headers=signed.headers)


@agent.post("/{device_id}/screenshots/{screenshot_id}/stored")
async def confirm_upload(
    screenshot_id: uuid.UUID, db: DbSession, current: CurrentDevice
) -> StoredOut:
    """Check the uploaded image. Only then can anyone see it."""
    known = await _own(db, current.device, screenshot_id)
    if known is None:
        raise not_found("The screenshot")
    if known.status == ScreenshotStatus.WAITING:
        intact = await service.confirm(known)
        if intact is None:
            return StoredOut(status="upload")
        if not intact:
            await db.delete(known)
            return StoredOut(status="discard")
    return StoredOut(status="stored")


async def _own(db: DbSession, device: Device, screenshot_id: uuid.UUID) -> Screenshot | None:
    found: Screenshot | None = await db.scalar(
        select(Screenshot).where(
            Screenshot.id == screenshot_id,
            Screenshot.organization_id == device.organization_id,
            Screenshot.device_id == device.id,
        )
    )
    return found


# Requests from people


def _query(tenant: TenantContext) -> Select[Screenshot, str, str]:
    return (
        select(Screenshot, Employee.full_name, Device.name)
        .join(Employee, Employee.id == Screenshot.employee_id)
        .join(Device, Device.id == Screenshot.device_id)
        .where(
            Screenshot.organization_id == tenant.org_id,
            service.visible(datetime.now(UTC)),
            visible_to(tenant),
        )
    )


async def page_of(
    db: DbSession,
    tenant: TenantContext,
    query: Select[Screenshot, str, str],
    days: tuple[date, date],
    page: PageParams,
) -> ScreenshotPage:
    first_day, last_day = days
    zone = await check_range(db, tenant, first_day, last_day)
    midnight = datetime.min.time()
    query = query.where(
        Screenshot.taken_at >= datetime.combine(first_day, midnight, zone),
        Screenshot.taken_at < datetime.combine(last_day + timedelta(days=1), midnight, zone),
    )
    total = await db.scalar(query.with_only_columns(func.count(), maintain_column_froms=True))
    rows = await db.execute(
        query.order_by(Screenshot.taken_at.desc(), Screenshot.id)
        .offset(page.offset)
        .limit(page.page_size)
    )
    return ScreenshotPage(
        timezone=zone.key,
        items=[service.out(*row) for row in rows],
        total=total or 0,
        page=page.page,
        page_size=page.page_size,
    )


@screenshots.get("")
async def list_screenshots(
    first_day: date,
    last_day: date,
    db: DbSession,
    tenant: Reader,
    page: Pagination,
    employee_id: uuid.UUID | None = None,
    device_id: uuid.UUID | None = None,
    team_id: uuid.UUID | None = None,
) -> ScreenshotPage:
    """What is known about the images, newest first. Seeing one needs ``/screenshots/open``."""
    query = _query(tenant)
    if employee_id:
        query = query.where(Screenshot.employee_id == employee_id)
    if device_id:
        query = query.where(Screenshot.device_id == device_id)
    if team_id:
        query = query.where(Employee.team_id == team_id)
    return await page_of(db, tenant, query, (first_day, last_day), page)


@screenshots.post("/open")
async def open_screenshots(body: OpenIn, db: DbSession, tenant: Reader) -> OpenOut:
    """Addresses of images for one minute. Each image counts as viewed by the caller."""
    rows = await db.execute(_query(tenant).where(Screenshot.id.in_(body.ids)))
    found = [row[0] for row in rows]
    if len(found) != len(set(body.ids)):
        raise not_found("A screenshot")
    return await service.open_images(db, found, tenant.user.id)


async def _visible(
    db: DbSession, tenant: TenantContext, screenshot_id: uuid.UUID
) -> tuple[Screenshot, str, str]:
    row = (await db.execute(_query(tenant).where(Screenshot.id == screenshot_id))).one_or_none()
    if row is None:
        raise not_found("The screenshot")
    return row[0], row[1], row[2]


async def views_of(db: DbSession, screenshot_id: uuid.UUID) -> list[ViewOut]:
    rows = await db.execute(
        select(User.full_name, ScreenshotView.viewed_at)
        .outerjoin_from(ScreenshotView, User, User.id == ScreenshotView.user_id)
        .where(ScreenshotView.screenshot_id == screenshot_id)
        .order_by(ScreenshotView.viewed_at.desc())
        .limit(100)
    )
    return [ViewOut(viewer_name=name, viewed_at=at) for name, at in rows]


@screenshots.get("/{screenshot_id}")
async def get_screenshot(
    screenshot_id: uuid.UUID, db: DbSession, tenant: Reader
) -> ScreenshotDetail:
    """One image's details, and the last 100 times that someone looked at it."""
    row = await _visible(db, tenant, screenshot_id)
    return ScreenshotDetail(
        **service.out(*row).model_dump(), views=await views_of(db, screenshot_id)
    )


@screenshots.delete("/{screenshot_id}", status_code=204)
async def delete_screenshot(
    screenshot_id: uuid.UUID, request: Request, db: DbSession, tenant: Deleter
) -> Response:
    """Delete the image for good. Its access log stays."""
    screenshot, _, _ = await _visible(db, tenant, screenshot_id)
    key = screenshot.storage_key
    await db.delete(screenshot)
    audit.record(
        db,
        request,
        "screenshot.deleted",
        actor_id=tenant.user.id,
        org_id=tenant.org_id,
        target_type="employee",
        target_id=screenshot.employee_id,
        details={"taken_at": screenshot.taken_at.isoformat()},
    )
    await db.flush()
    # Last, because it cannot be undone. If it fails, nothing above is saved either.
    await service.in_storage(lambda: get_storage().delete([key]))
    return Response(status_code=204)
