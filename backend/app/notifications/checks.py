"""Regular jobs that notice what people want to be told about."""

import asyncio
import uuid
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from redis import Redis
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.analytics.service import Scope, each_person, people_in
from app.billing.entitlements import access_end, entitlements_now, state_of
from app.billing.models import Subscription, SubscriptionPlan
from app.billing.provider import configured
from app.core.config import get_settings
from app.core.db import worker_session
from app.core.errors import ApiError
from app.core.logging import get_logger
from app.devices import service as devices
from app.devices.models import Device
from app.employees.models import Employee, EmployeeStatus
from app.notifications.kinds import PROBLEMS
from app.notifications.service import notify, recipients
from app.organizations.models import Organization, OrganizationSettings
from app.organizations.permissions import Permission
from app.worker.celery_app import celery_app
from app.worker.tenant import acting_for

log = get_logger(__name__)

SILENT_AFTER = timedelta(days=3)
# Long gone computers are no news.
SILENT_UNTIL = timedelta(days=14)
WARN_BEFORE = timedelta(days=3)
# In the organization's time zone. Yesterday is over then for most night shifts too.
SUMMARY_HOUR = 7


def _organizations() -> list[uuid.UUID]:
    with worker_session() as db:
        found = db.scalars(select(func.organization_ids())).all()
    return list(found)


@celery_app.task(name="notifications.check")
def check() -> None:
    now, failed = datetime.now(UTC), 0
    for org_id in _organizations():
        try:
            with worker_session(org_id) as db:
                if db.get_one(Organization, org_id).status != "active":
                    continue
                if entitlements_now(db, org_id).has_access:
                    _check_devices(db, org_id, now)
                _check_subscription(db, org_id, now)
        except Exception as error:
            # The others are still checked, and the job counts as failed at the end.
            failed += 1
            log.error("notification_check_failed", organization_id=str(org_id), exc_info=error)
    if failed:
        raise RuntimeError(f"{failed} organizations could not be checked")


def _check_devices(db: Session, org_id: uuid.UUID, now: datetime) -> None:
    rows = db.execute(
        select(Device, Employee)
        .join(Employee, Employee.id == Device.employee_id)
        .where(
            Device.organization_id == org_id,
            Device.revoked_at.is_(None),
            Device.last_seen_at > now - SILENT_UNTIL,
            Employee.status == EmployeeStatus.ACTIVE,
            devices.has_issues() | (Device.last_seen_at < now - SILENT_AFTER),
        )
    ).all()
    year, week, _ = now.isocalendar()
    for device, employee in rows:
        about = {"device": device.name, "employee": employee.full_name}
        if device.last_seen_at < now - SILENT_AFTER:
            last_seen = device.last_seen_at.date().isoformat()
            notify(
                db,
                org_id,
                "device_silent",
                {**about, "last_seen": last_seen},
                key=f"silent:{device.id}:{last_seen}",
                about=employee,
            )
            continue
        for issue in devices.issues_of(device):
            # A notice that waits for the employee is shown to that person, and is no fault.
            if issue in PROBLEMS:
                notify(
                    db,
                    org_id,
                    "device_problem",
                    {**about, "issue": issue},
                    # Told again each week, for as long as it lasts.
                    key=f"problem:{device.id}:{issue}:{year}-{week}",
                    about=employee,
                )


def _check_subscription(db: Session, org_id: uuid.UUID, now: datetime) -> None:
    if configured() is None:
        return
    rows = db.execute(
        select(Subscription, SubscriptionPlan.name)
        .join(SubscriptionPlan, SubscriptionPlan.id == Subscription.plan_id)
        .where(Subscription.organization_id == org_id, Subscription.access_until.is_not(None))
    ).all()
    allowed = entitlements_now(db, org_id)
    zone = ZoneInfo(db.get_one(OrganizationSettings, org_id).timezone)

    def tell(event: str, row: Subscription, plan: str, moment: datetime) -> None:
        until = moment.astimezone(zone).date().isoformat()
        name = "trial" if row.status == "trial" else plan
        notify(
            db,
            org_id,
            "subscription",
            {"event": event, "plan": name, "until": until},
            key=f"subscription:{row.id}:{event}:{until}",
        )

    if not allowed.has_access:
        ends = [(end, row, plan) for row, plan in rows if (end := access_end(row))]
        if ends:
            end, row, plan = max(ends, key=lambda found: found[0])
            if end > now - WARN_BEFORE:
                tell("ended", row, plan, end)
        return
    for row, plan in rows:
        if row.id != allowed.subscription_id or row.access_until is None:
            continue
        state = state_of(allowed, row)
        if state == "past_due":
            tell("payment_failed", row, plan, row.access_until)
        ends_itself = state in ("trial", "granted") or row.cancel_at_end
        followed = any(
            other.access_until and other.access_until > row.access_until for other, _ in rows
        )
        if ends_itself and not followed and row.access_until < now + WARN_BEFORE:
            tell("ending", row, plan, row.access_until)


@celery_app.task(name="notifications.attendance", soft_time_limit=1500, time_limit=1560)
def attendance_summaries() -> None:
    """Tell everyone who can see attendance how yesterday was, once and in the morning."""
    now = datetime.now(UTC)
    failed = 0
    with Redis.from_url(get_settings().redis_url.get_secret_value(), socket_timeout=5) as redis:
        for org_id in _organizations():
            with worker_session(org_id) as db:
                organization = db.get_one(Organization, org_id)
                zone = ZoneInfo(db.get_one(OrganizationSettings, org_id).timezone)
                local = now.astimezone(zone)
                day = local.date() - timedelta(days=1)
                done = f"attendance-told:{org_id}:{day}"
                if (
                    organization.status != "active"
                    or not SUMMARY_HOUR <= local.hour < SUMMARY_HOUR + 5
                    or redis.exists(done)
                    or not entitlements_now(db, org_id).has_access
                ):
                    continue
                people = recipients(db, org_id, Permission.ATTENDANCE_READ)
            before = failed
            for user_id in people:
                try:
                    late, absent = asyncio.run(_count(user_id, org_id, day, now))
                except ApiError as error:
                    # Someone whose rights ended meanwhile. The others still hear about it.
                    log.warning("attendance_not_told", error=error.code)
                    continue
                except Exception as error:
                    failed += 1
                    log.error("attendance_summary_failed", exc_info=error)
                    continue
                if late or absent:
                    with worker_session(org_id) as db:
                        notify(
                            db,
                            org_id,
                            "attendance_summary",
                            {"day": day.isoformat(), "late": late, "absent": absent},
                            key=f"attendance:{day}",
                            only=[user_id],
                        )
            if failed == before:
                redis.set(done, "1", ex=86_400)
    if failed:
        raise RuntimeError(f"{failed} attendance summaries failed")


async def _count(
    user_id: uuid.UUID, org_id: uuid.UUID, day: date, now: datetime
) -> tuple[int, int]:
    late = absent = 0
    scope = Scope(day, day)
    async with acting_for(user_id, org_id, Permission.ATTENDANCE_READ) as (db, tenant):
        async for _, days in each_person(db, await people_in(db, tenant, scope), scope, now):
            for found in days:
                late += found.late_seconds > 0
                absent += found.status == "absent" and not found.is_current
    return late, absent
