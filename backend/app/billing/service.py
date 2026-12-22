import uuid
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from app.billing.entitlements import employees_query
from app.billing.models import (
    Interval,
    PlanPrice,
    ProviderPrice,
    Subscription,
    SubscriptionPlan,
    SubscriptionStatus,
)
from app.billing.pricing import Quote, quote
from app.billing.provider import (
    PaymentError,
    PaymentProvider,
    RemoteStatus,
    configured,
    get_provider,
)
from app.billing.schemas import ChangeIn
from app.core.config import get_settings
from app.core.errors import ApiError, not_found
from app.organizations.models import Organization

EVENT_TASK = "billing.process_event"
CHECKOUT_LASTS = timedelta(days=1)
TRIAL_PLAN = "business"
TRIAL_SEATS = 25
PAID = (SubscriptionStatus.ACTIVE, SubscriptionStatus.PAST_DUE)
LIVE = tuple(s for s in SubscriptionStatus if s != SubscriptionStatus.ENDED)


async def start_trial(db: AsyncSession, org_id: uuid.UUID) -> None:
    plan_id = await db.scalar(select(SubscriptionPlan.id).where(SubscriptionPlan.key == TRIAL_PLAN))
    if plan_id is None:
        raise RuntimeError("the plan for trials is missing")
    now = datetime.now(UTC)
    db.add(
        Subscription(
            organization_id=org_id,
            plan_id=plan_id,
            status=SubscriptionStatus.TRIAL,
            seats=TRIAL_SEATS,
            access_from=now,
            access_until=now + timedelta(days=get_settings().trial_days),
        )
    )


async def grant(
    db: AsyncSession, org_id: uuid.UUID, plan_key: str, seats: int, until: datetime
) -> tuple[SubscriptionPlan, Subscription]:
    """Give a plan that was agreed individually, without a payment provider. It ends by itself."""
    now = datetime.now(UTC)
    if not now < until <= now + timedelta(days=5 * 366):
        raise ApiError(422, "invalid_range", "Choose an end within the next five years.")
    await db.execute(select(Organization.id).where(Organization.id == org_id).with_for_update())
    rows = await live_rows(db, org_id, lock=True)
    if any(row.external_id for row in rows):
        raise ApiError(
            409,
            "has_payments",
            "This organization has a paid subscription or an open payment. It has to end first.",
        )
    plan = await db.scalar(select(SubscriptionPlan).where(SubscriptionPlan.key == plan_key))
    if plan is None:
        raise not_found("The plan")
    employees = await db.scalar(employees_query(org_id)) or 0
    if seats < employees:
        raise ApiError(
            409, "too_few_seats", f"They have {employees} active employees. Choose as many seats."
        )
    end_now(rows, now)
    row = Subscription(
        id=uuid.uuid4(),
        organization_id=org_id,
        plan_id=plan.id,
        status=SubscriptionStatus.GRANTED,
        seats=seats,
        access_from=now,
        access_until=until,
    )
    db.add(row)
    await db.flush()
    return plan, row


async def end_grant(db: AsyncSession, org_id: uuid.UUID) -> Subscription:
    rows = await live_rows(db, org_id, lock=True)
    given = [r for r in rows if r.status in (SubscriptionStatus.GRANTED, SubscriptionStatus.TRIAL)]
    if not given:
        raise ApiError(409, "nothing_to_end", "There is no trial or individual plan.")
    end_now(given, datetime.now(UTC))
    await db.flush()
    return given[-1]


def end_now(rows: Sequence[Subscription], now: datetime) -> None:
    for row in rows:
        row.status, row.ended_at = SubscriptionStatus.ENDED, now
        if row.access_until and row.access_until > now:
            row.access_until = now


async def live_rows(
    db: AsyncSession, org_id: uuid.UUID, *, lock: bool = False
) -> Sequence[Subscription]:
    query = (
        select(Subscription)
        .where(Subscription.organization_id == org_id, Subscription.status.in_(LIVE))
        .order_by(Subscription.created_at, Subscription.id)
    )
    return (await db.scalars(query.with_for_update() if lock else query)).all()


async def find_price(db: AsyncSession, change: ChangeIn) -> tuple[SubscriptionPlan, PlanPrice]:
    row = (
        await db.execute(
            select(SubscriptionPlan, PlanPrice)
            .join(PlanPrice, PlanPrice.plan_id == SubscriptionPlan.id)
            .where(
                SubscriptionPlan.key == change.plan,
                SubscriptionPlan.is_public,
                PlanPrice.interval == change.interval,
                PlanPrice.is_active,
            )
        )
    ).one_or_none()
    if row is None:
        raise not_found("The plan")
    return row[0], row[1]


async def plan_change(
    db: AsyncSession, org_id: uuid.UUID, change: ChangeIn, rows: Sequence[Subscription]
) -> tuple[SubscriptionPlan, PlanPrice, Quote]:
    plan, price = await find_price(db, change)
    employees = await db.scalar(employees_query(org_id)) or 0
    if change.seats < employees:
        raise ApiError(
            409, "too_few_seats", f"You have {employees} active employees. Choose as many seats."
        )
    if plan.max_seats is not None and change.seats > plan.max_seats:
        raise ApiError(409, "too_many_seats", f"This plan has up to {plan.max_seats} seats.")
    now = datetime.now(UTC)
    current = next((r for r in reversed(rows) if r.status in PAID and r.price_id), None)
    paid = None
    if current is not None:
        old = await db.get_one(PlanPrice, current.price_id)
        same = (old.plan_id, old.interval, current.seats) == (plan.id, price.interval, change.seats)
        if same and current.status == SubscriptionStatus.ACTIVE and not current.cancel_at_end:
            raise ApiError(409, "no_change", "This is your current subscription.")
        if old.currency != price.currency:
            raise ApiError(409, "other_currency", "The currency of a subscription cannot change.")
        paid = current, old
    return plan, price, quote(price, change.seats, paid, now)


def explain(error: PaymentError) -> ApiError:
    texts = {
        "provider_busy": "The payment provider does not answer. Try again in a few minutes.",
        "provider_setup": "The payment provider refused the keys of this server.",
    }
    text = texts.get(error.code, "The payment provider refused this request.")
    return ApiError(502, error.code, text)


async def _external_price(
    db: AsyncSession, provider: PaymentProvider, plan: SubscriptionPlan, price: PlanPrice
) -> str:
    known = await db.get(ProviderPrice, (price.id, provider.account))
    if known is not None:
        return known.external_id
    name = f"WorkPulse {plan.name}, one employee"
    external_id = await run_in_threadpool(
        provider.create_price, name, price.amount, price.currency, Interval(price.interval)
    )
    # Two first customers at once make two prices there. Both are right, and one is kept.
    await db.execute(
        insert(ProviderPrice)
        .values(price_id=price.id, provider=provider.account, external_id=external_id)
        .on_conflict_do_nothing()
    )
    return external_id


def _close_checkout(provider: PaymentProvider, external_id: str) -> None:
    """Close an open payment page, but never one on which someone has just paid."""
    status = provider.fetch(external_id).status
    if status == RemoteStatus.ENDED:
        return
    if status != RemoteStatus.NEW:
        raise ApiError(
            409, "payment_arrived", "Your payment has just arrived. Look again in a few minutes."
        )
    provider.cancel(external_id, at_period_end=False)


async def start_checkout(db: AsyncSession, org_id: uuid.UUID, change: ChangeIn) -> Subscription:
    """Prepare a payment. It changes nothing until the provider confirms that it was paid."""
    provider = get_provider()
    # One checkout at a time, and no new employees between the count and the end of this.
    await db.execute(select(Organization.id).where(Organization.id == org_id).with_for_update())
    rows = await live_rows(db, org_id, lock=True)
    plan, price, cost = await plan_change(db, org_id, change, rows)
    now = datetime.now(UTC)
    row = Subscription(
        id=uuid.uuid4(),
        organization_id=org_id,
        plan_id=plan.id,
        price_id=price.id,
        status=SubscriptionStatus.CHECKOUT,
        seats=change.seats,
        starts_at=cost.starts_at,
        upfront_amount=cost.due_now if cost.starts_at else 0,
        provider=configured(),
    )
    try:
        for old in rows:
            if old.status == SubscriptionStatus.CHECKOUT and old.external_id:
                # Otherwise someone could pay twice, from two open pages.
                await run_in_threadpool(_close_checkout, provider, old.external_id)
                old.status, old.ended_at = SubscriptionStatus.ENDED, now
        remote = await run_in_threadpool(
            provider.create_subscription,
            await _external_price(db, provider, plan, price),
            Interval(price.interval),
            change.seats,
            currency=price.currency,
            reference=str(row.id),
            starts_at=cost.starts_at,
            upfront=row.upfront_amount,
            expires_at=now + CHECKOUT_LASTS,
        )
    except PaymentError as error:
        raise explain(error) from error
    row.external_id, row.checkout_url = remote.id, remote.checkout_url
    if not (row.checkout_url or "").startswith("https://") and get_settings().is_deployed:
        raise ApiError(502, "provider_refused", "The payment provider gave no payment page.")
    db.add(row)
    await db.flush()
    return row


async def cancel(db: AsyncSession, org_id: uuid.UUID) -> Subscription:
    """End the subscription with the time that is paid. A failed one ends at once."""
    provider = get_provider()
    rows = await live_rows(db, org_id, lock=True)
    current = next((r for r in reversed(rows) if r.status in PAID and not r.cancel_at_end), None)
    coming = [r for r in rows if r.status == SubscriptionStatus.SCHEDULED]
    if current is None and not coming:
        raise ApiError(409, "nothing_to_cancel", "There is no subscription that would be renewed.")
    now = datetime.now(UTC)
    try:
        for row in coming:
            await run_in_threadpool(provider.cancel, str(row.external_id), at_period_end=False)
            row.status, row.ended_at, row.access_until = SubscriptionStatus.ENDED, now, None
        if current is not None:
            # A new plan whose regular charges have not begun has no period that could end.
            running = current.status == SubscriptionStatus.ACTIVE and (
                current.starts_at is None or current.starts_at <= now
            )
            await run_in_threadpool(
                provider.cancel, str(current.external_id), at_period_end=running
            )
            current.cancel_at_end = True
            if not running:
                current.status, current.ended_at = SubscriptionStatus.ENDED, now
    except PaymentError as error:
        raise explain(error) from error
    await db.flush()
    return current or coming[-1]
