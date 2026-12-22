"""What an organization may use now. Every limit in the product asks here."""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Literal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session

from app.billing.models import Feature, Subscription, SubscriptionPlan, SubscriptionStatus
from app.billing.provider import configured
from app.core.errors import ApiError
from app.employees.models import Employee, EmployeeStatus
from app.organizations.models import Organization
from app.reports.models import ReportJob
from app.screenshots.models import Screenshot, ScreenshotStatus

# A renewal can fail for harmless reasons, and nobody's records should stop on that day.
GRACE = timedelta(days=7)
KEEPS_GRACE = {
    SubscriptionStatus.ACTIVE,
    SubscriptionStatus.PAST_DUE,
    SubscriptionStatus.SCHEDULED,
}
MEGABYTE = 1_000_000

NAMES = {
    Feature.REPORTS: "Reports are",
    Feature.SCREENSHOTS: "Screenshots are",
    Feature.AI: "AI summaries are",
}


@dataclass(frozen=True)
class Entitlements:
    """``None`` as a limit means that there is none."""

    features: frozenset[Feature]
    seats: int | None = None
    storage_bytes: int | None = None
    ai_tokens: int | None = None
    plan_name: str | None = None
    subscription_id: uuid.UUID | None = None
    # Since when nothing is paid. Then records stay readable, and nothing new is recorded.
    ended_at: datetime | None = None

    @property
    def has_access(self) -> bool:
        return self.ended_at is None


# Without a payment provider nobody could pay, so nothing is limited. See docs/BILLING.md.
UNLIMITED = Entitlements(features=frozenset(Feature))
LONG_AGO = datetime(2000, 1, 1, tzinfo=UTC)


def access_end(row: Subscription) -> datetime | None:
    """When this subscription stops to give access, with the days of grace."""
    if row.access_until is None:
        return None
    return row.access_until + (GRACE if row.status in KEEPS_GRACE else timedelta())


def decide(rows: list[tuple[Subscription, SubscriptionPlan]], now: datetime) -> Entitlements:
    ends = [LONG_AGO]
    best: tuple[Subscription, SubscriptionPlan] | None = None
    for row, plan in rows:
        end = access_end(row)
        if end is None or row.access_from is None or row.access_from > now:
            continue
        if end <= now:
            ends.append(end)
        elif best is None or (row.access_from, row.created_at) > (
            best[0].access_from,
            best[0].created_at,
        ):
            best = row, plan
    if best is None:
        return Entitlements(
            features=frozenset(), seats=0, storage_bytes=0, ai_tokens=0, ended_at=max(ends)
        )
    row, plan = best
    return Entitlements(
        features=frozenset(f for f in Feature if f.value in plan.features),
        seats=row.seats,
        storage_bytes=plan.storage_mb_per_seat * MEGABYTE * row.seats,
        ai_tokens=plan.ai_tokens_per_seat * row.seats,
        plan_name=plan.name,
        subscription_id=row.id,
    )


State = Literal["unlimited", "trial", "granted", "active", "past_due", "ended"]


def state_of(allowed: Entitlements, current: Subscription | None) -> State:
    if configured() is None:
        return "unlimited"
    if not allowed.has_access or current is None:
        return "ended"
    if current.status == SubscriptionStatus.TRIAL:
        return "trial"
    if current.status == SubscriptionStatus.GRANTED:
        return "granted"
    return "past_due" if current.status == SubscriptionStatus.PAST_DUE else "active"


def _query(org_id: uuid.UUID):  # type: ignore[no-untyped-def]
    return (
        select(Subscription, SubscriptionPlan)
        .join(SubscriptionPlan, SubscriptionPlan.id == Subscription.plan_id)
        .where(Subscription.organization_id == org_id, Subscription.access_until.is_not(None))
    )


async def entitlements_of(db: AsyncSession, org_id: uuid.UUID) -> Entitlements:
    if configured() is None:
        return UNLIMITED
    rows = [(r[0], r[1]) for r in await db.execute(_query(org_id))]
    return decide(rows, datetime.now(UTC))


def entitlements_now(db: Session, org_id: uuid.UUID) -> Entitlements:
    """The same for background jobs without an event loop."""
    if configured() is None:
        return UNLIMITED
    return decide([(r[0], r[1]) for r in db.execute(_query(org_id))], datetime.now(UTC))


async def assert_feature(db: AsyncSession, org_id: uuid.UUID, feature: Feature) -> Entitlements:
    found = await entitlements_of(db, org_id)
    if not found.has_access:
        raise ApiError(403, "subscription_ended", "Your organization has no active subscription.")
    if feature not in found.features:
        raise ApiError(403, "plan_feature", f"{NAMES[feature]} not part of your plan.")
    return found


async def assert_free_seat(db: AsyncSession, org_id: uuid.UUID) -> None:
    """Call it before an employee becomes active. The lock makes parallel requests wait."""
    if configured() is None:
        return
    await db.execute(select(Organization.id).where(Organization.id == org_id).with_for_update())
    found = await entitlements_of(db, org_id)
    if not found.has_access:
        raise ApiError(403, "subscription_ended", "Your organization has no active subscription.")
    employees = await db.scalar(employees_query(org_id)) or 0
    if found.seats is not None and employees >= found.seats:
        raise ApiError(
            409, "seat_limit", f"All {found.seats} seats of your plan are taken. Add seats first."
        )
    # Otherwise someone could choose few seats, add many employees, and only then pay.
    chosen = await db.scalar(
        select(func.min(Subscription.seats)).where(
            Subscription.organization_id == org_id,
            Subscription.status.in_([SubscriptionStatus.CHECKOUT, SubscriptionStatus.SCHEDULED]),
        )
    )
    if chosen is not None and employees >= chosen:
        raise ApiError(
            409,
            "seat_limit",
            f"You have chosen a plan with {chosen} seats. Choose more seats first.",
        )


def employees_query(org_id: uuid.UUID):  # type: ignore[no-untyped-def]
    return (
        select(func.count())
        .select_from(Employee)
        .where(Employee.organization_id == org_id, Employee.status == EmployeeStatus.ACTIVE)
    )


def storage_query(org_id: uuid.UUID):  # type: ignore[no-untyped-def]
    pictures = (
        select(func.coalesce(func.sum(Screenshot.size_bytes), 0))
        .where(Screenshot.organization_id == org_id, Screenshot.status == ScreenshotStatus.STORED)
        .scalar_subquery()
    )
    reports = (
        select(func.coalesce(func.sum(ReportJob.size_bytes), 0))
        .where(ReportJob.organization_id == org_id)
        .scalar_subquery()
    )
    return select(pictures + reports)
