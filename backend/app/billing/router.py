import hashlib
import uuid
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, Request
from kombu.exceptions import OperationalError
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from starlette.concurrency import run_in_threadpool

from app.ai.service import tokens_allowed, tokens_used
from app.audit import service as audit
from app.auth.deps import DbSession, TenantContext, tenant_with
from app.billing import service
from app.billing.entitlements import (
    access_end,
    employees_query,
    entitlements_of,
    storage_query,
)
from app.billing.models import (
    Feature,
    Invoice,
    PlanPrice,
    Subscription,
    SubscriptionPlan,
    SubscriptionStatus,
    WebhookEvent,
)
from app.billing.provider import PROVIDERS, InvalidSignature, configured, get_provider
from app.billing.schemas import (
    ChangeIn,
    CheckoutOut,
    InvoiceOut,
    NextOut,
    PlanOut,
    PriceOut,
    QuoteOut,
    ReceivedOut,
    SubscriptionOut,
    Usage,
)
from app.core.errors import ApiError, not_found
from app.core.logging import get_logger
from app.core.ratelimit import Limit, enforce
from app.organizations.permissions import Permission
from app.worker.celery_app import celery_app

router = APIRouter(prefix="/billing", tags=["billing"])
log = get_logger(__name__)

Reader = Annotated[TenantContext, Depends(tenant_with(Permission.BILLING_READ))]
Manager = Annotated[TenantContext, Depends(tenant_with(Permission.BILLING_MANAGE))]

CHECKOUTS = Limit("checkout", 20, 3600)
MAX_EVENT_BYTES = 256 * 1024


@router.get("/plans")
async def list_plans(db: DbSession) -> list[PlanOut]:
    """The public price list. It needs no account."""
    plans = (
        await db.scalars(
            select(SubscriptionPlan)
            .where(SubscriptionPlan.is_public)
            .order_by(SubscriptionPlan.position)
        )
    ).all()
    prices = (await db.scalars(select(PlanPrice).where(PlanPrice.is_active))).all()
    return [
        PlanOut(
            key=plan.key,
            name=plan.name,
            description=plan.description,
            features=[Feature(f) for f in plan.features],
            max_seats=plan.max_seats,
            storage_mb_per_seat=plan.storage_mb_per_seat,
            ai_tokens_per_seat=plan.ai_tokens_per_seat,
            prices=[
                PriceOut.model_validate(p, from_attributes=True)
                for p in sorted(prices, key=lambda p: p.interval)
                if p.plan_id == plan.id
            ],
        )
        for plan in plans
    ]


@router.get("/subscription")
async def get_subscription(db: DbSession, tenant: Reader) -> SubscriptionOut:
    """The plan in use, how much of it is used, and what comes next."""
    allowed = await entitlements_of(db, tenant.org_id)
    provider = configured()
    rows = (
        await db.scalars(
            select(Subscription)
            .where(Subscription.organization_id == tenant.org_id)
            .order_by(Subscription.created_at.desc(), Subscription.id)
        )
    ).all()
    current = next((r for r in rows if r.id == allowed.subscription_id), None)
    if current is None and provider:
        # The one that ended last, so that the page can say what ended.
        over = [r for r in rows if r.access_until and r.access_from]
        current = max(over, key=lambda r: access_end(r) or r.created_at, default=None)
    if provider is None:
        status = "unlimited"
        current = None
    elif not allowed.has_access or current is None:
        status = "ended"
    elif current.status == SubscriptionStatus.TRIAL:
        status = "trial"
    elif current.status == SubscriptionStatus.PAST_DUE:
        status = "past_due"
    else:
        status = "active"
    plan = await db.get_one(SubscriptionPlan, current.plan_id) if current else None
    price = await db.get(PlanPrice, current.price_id) if current and current.price_id else None
    coming = next(
        (
            r
            for r in rows
            if r.status == SubscriptionStatus.SCHEDULED
            or (
                r.status == SubscriptionStatus.CHECKOUT
                and r.created_at > datetime.now(UTC) - service.CHECKOUT_LASTS
            )
        ),
        None,
    )
    return SubscriptionOut.model_validate(
        {
            "provider_name": PROVIDERS[provider].title if provider else None,
            "status": status,
            "plan": plan.key if plan else None,
            "plan_name": plan.name if plan else None,
            "interval": price.interval if price else None,
            "recurring": price.amount * current.seats if price and current else None,
            "currency": price.currency if price else None,
            "access_until": current.access_until if current else None,
            "grace_until": access_end(current) if current else None,
            "cancel_at_end": current is not None
            and (current.cancel_at_end or current.status == SubscriptionStatus.ENDED),
            "features": sorted(allowed.features),
            "seats": Usage(
                used=await db.scalar(employees_query(tenant.org_id)) or 0, limit=allowed.seats
            ),
            "storage_bytes": Usage(
                used=await db.scalar(storage_query(tenant.org_id)) or 0,
                limit=allowed.storage_bytes,
            ),
            "ai_tokens": Usage(
                used=await tokens_used(db, tenant.org_id), limit=tokens_allowed(allowed)
            ),
            "next": await _next(db, coming) if coming else None,
        }
    )


async def _next(db: DbSession, row: Subscription) -> NextOut:
    plan = await db.get_one(SubscriptionPlan, row.plan_id)
    price = await db.get_one(PlanPrice, row.price_id)
    return NextOut.model_validate(
        {
            "status": row.status,
            "plan": plan.key,
            "plan_name": plan.name,
            "seats": row.seats,
            "interval": price.interval,
            "starts_at": row.starts_at,
            "checkout_url": row.checkout_url if row.status == SubscriptionStatus.CHECKOUT else None,
        }
    )


@router.post("/quote")
async def get_quote(body: ChangeIn, db: DbSession, tenant: Manager) -> QuoteOut:
    """What a change would cost now and later. It changes nothing."""
    get_provider()
    rows = await service.live_rows(db, tenant.org_id)
    _, price, cost = await service.plan_change(db, tenant.org_id, body, rows)
    return QuoteOut(
        due_now=cost.due_now,
        recurring=cost.recurring,
        currency=price.currency,
        interval=body.interval,
        starts_at=cost.starts_at,
        immediate=cost.immediate,
    )


@router.post("/checkout")
async def start_checkout(
    body: ChangeIn, request: Request, db: DbSession, tenant: Manager
) -> CheckoutOut:
    """Get a payment page. The plan changes when the provider confirms the payment, not before."""
    await enforce(CHECKOUTS, str(tenant.org_id))
    row = await service.start_checkout(db, tenant.org_id, body)
    _record(db, request, tenant, "billing.checkout_started", row, body.model_dump(mode="json"))
    if row.checkout_url is None:
        raise ApiError(502, "provider_refused", "The payment provider gave no payment page.")
    return CheckoutOut(url=row.checkout_url)


@router.post("/cancel")
async def cancel_subscription(request: Request, db: DbSession, tenant: Manager) -> SubscriptionOut:
    """Stop the renewal. What is paid stays usable until its end."""
    row = await service.cancel(db, tenant.org_id)
    _record(db, request, tenant, "billing.cancelled", row, {})
    return await get_subscription(db, tenant)


@router.get("/invoices")
async def list_invoices(db: DbSession, tenant: Reader) -> list[InvoiceOut]:
    rows = await db.scalars(
        select(Invoice)
        .where(Invoice.organization_id == tenant.org_id)
        .order_by(Invoice.issued_at.desc(), Invoice.id)
        .limit(200)
    )
    return [InvoiceOut.model_validate(row) for row in rows]


@router.post("/webhooks/{provider}")
async def receive_event(
    provider: str, request: Request, tasks: BackgroundTasks, db: DbSession
) -> ReceivedOut:
    """Messages of the payment provider. Only their signature proves where they come from."""
    if provider != configured():
        raise not_found("The provider")
    body = b""
    async for chunk in request.stream():
        body += chunk
        if len(body) > MAX_EVENT_BYTES:
            raise ApiError(413, "too_large", "The message is too large.")
    try:
        event = get_provider().read_event(request.headers, body)
    except InvalidSignature as error:
        log.warning("billing_signature_invalid", ip=audit.client_ip(request))
        raise ApiError(400, "invalid_signature", "The signature is not valid.") from error
    event_id = await db.scalar(
        insert(WebhookEvent)
        .values(
            id=uuid.uuid4(),
            provider=provider,
            digest=hashlib.sha256(body).hexdigest(),
            event_id=event.event_id,
            kind=event.kind,
            external_subscription_id=event.subscription_id,
            status="waiting",
            attempts=0,
            received_at=datetime.now(UTC),
        )
        .on_conflict_do_nothing()
        .returning(WebhookEvent.id)
    )
    if event_id is not None:
        # Runs after the commit. If it cannot be queued, the regular check finds the event.
        tasks.add_task(_enqueue, event_id)
    return ReceivedOut()


async def _enqueue(event_id: uuid.UUID) -> None:
    try:
        await run_in_threadpool(
            celery_app.send_task, service.EVENT_TASK, args=[str(event_id)], retry=False
        )
    except OperationalError as error:
        log.error("billing_enqueue_failed", exc_info=error)


def _record(
    db: DbSession,
    request: Request,
    tenant: TenantContext,
    action: str,
    row: Subscription,
    details: dict[str, object],
) -> None:
    audit.record(
        db,
        request,
        action,
        actor_id=tenant.user.id,
        org_id=tenant.org_id,
        target_type="subscription",
        target_id=row.id,
        details=details,
    )
