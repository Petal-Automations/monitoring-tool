"""Bring subscriptions in line with the payment provider.

A webhook only says that something happened. What is true is then read from the provider itself, so
a repeated, late or reordered message cannot do any harm, and a lost one is made up for later.
"""

import uuid
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta

from redis import Redis
from sqlalchemy import delete, func, select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.audit.models import AuditLog
from app.billing.api_usage import key_of
from app.billing.entitlements import employees_query, entitlements_now, storage_query
from app.billing.models import (
    Invoice,
    Subscription,
    SubscriptionStatus,
    UsageRecord,
    WebhookEvent,
)
from app.billing.provider import (
    PaymentError,
    PaymentProvider,
    RemoteInvoice,
    RemoteStatus,
    RemoteSubscription,
    configured,
    get_provider,
)
from app.billing.service import EVENT_TASK, LIVE
from app.core.config import get_settings
from app.core.db import worker_session
from app.core.logging import get_logger
from app.worker.celery_app import celery_app

log = get_logger(__name__)

SOON = timedelta(minutes=10)
DAILY = timedelta(days=1)
RETRY_EVENTS = timedelta(days=7)
KEEP_EVENTS = timedelta(days=90)
WATCHED = (
    SubscriptionStatus.CHECKOUT,
    SubscriptionStatus.SCHEDULED,
    SubscriptionStatus.PAST_DUE,
)


def _live(db: Session, org_id: uuid.UUID) -> list[Subscription]:
    """All locked in the same order, so that two jobs wait for each other."""
    return list(
        db.scalars(
            select(Subscription)
            .where(Subscription.organization_id == org_id, Subscription.status.in_(LIVE))
            .order_by(Subscription.created_at, Subscription.id)
            .with_for_update()
        )
    )


def sync(org_id: uuid.UUID, subscription_id: uuid.UUID) -> None:
    provider = get_provider()
    with worker_session(org_id) as db:
        row = next((r for r in _live(db, org_id) if r.id == subscription_id), None)
        if row is None or row.external_id is None:
            return
        now = datetime.now(UTC)
        remote = provider.fetch(row.external_id)
        invoices = provider.invoices(row.external_id)
        _save_invoices(db, row, invoices)
        before = {"status": row.status, "seats": row.seats}
        apply(row, remote, invoices, now)
        row.synced_at = now
        after = {"status": row.status, "seats": row.seats}
        if before != after:
            changes = {
                k: {"from": before[k], "to": after[k]} for k in after if before[k] != after[k]
            }
            _audit(db, row, "billing.subscription_changed", changes)
            log.info("subscription_changed", organization_id=str(org_id), **after)
    # In its own transaction, so that paid access never waits for the end of the old one.
    _end_older(provider, org_id, subscription_id)


def apply(
    row: Subscription, remote: RemoteSubscription, invoices: list[RemoteInvoice], now: datetime
) -> None:
    """The only place that gives access for money."""
    row.seats = remote.seats
    if remote.checkout_url:
        row.checkout_url = remote.checkout_url
    if remote.status == RemoteStatus.ENDED:
        # What is paid stays usable until its end.
        row.status, row.ended_at = SubscriptionStatus.ENDED, now
    elif remote.status == RemoteStatus.FAILING:
        row.status = SubscriptionStatus.PAST_DUE
    elif remote.status == RemoteStatus.ACTIVE and remote.paid_until:
        row.status = SubscriptionStatus.ACTIVE
        row.access_from = row.access_from or now
        row.access_until = max(row.access_until or remote.paid_until, remote.paid_until)
    elif remote.status == RemoteStatus.AUTHORIZED and row.starts_at:
        paid = row.upfront_amount and any(
            i.status == "paid" and i.amount >= row.upfront_amount for i in invoices
        )
        if paid:
            row.status = SubscriptionStatus.ACTIVE
            row.access_from = row.access_from or now
        else:
            row.status = SubscriptionStatus.SCHEDULED
            row.access_from = row.starts_at
        row.access_until = row.starts_at
    # Otherwise nothing is paid yet, and nothing changes.


def _save_invoices(db: Session, row: Subscription, invoices: list[RemoteInvoice]) -> None:
    for found in invoices:
        values = {
            "status": found.status,
            "amount": found.amount,
            "currency": found.currency,
            "issued_at": found.issued_at,
            "paid_at": found.paid_at,
            "payment_id": found.payment_id,
            "url": found.url if (found.url or "").startswith("https://") else None,
        }
        query = insert(Invoice).values(
            id=uuid.uuid4(),
            organization_id=row.organization_id,
            subscription_id=row.id,
            provider=row.provider,
            external_id=found.id,
            **values,
        )
        db.execute(
            query.on_conflict_do_update(index_elements=["provider", "external_id"], set_=values)
        )


def _end_older(provider: PaymentProvider, org_id: uuid.UUID, subscription_id: uuid.UUID) -> None:
    with worker_session(org_id) as db:
        rows = _live(db, org_id)
        row = next((r for r in rows if r.id == subscription_id), None)
        if row is None or row.status not in (
            SubscriptionStatus.ACTIVE,
            SubscriptionStatus.SCHEDULED,
        ):
            return
        now = datetime.now(UTC)
        for old in rows[: rows.index(row)]:
            paid = old.status in (SubscriptionStatus.ACTIVE, SubscriptionStatus.PAST_DUE)
            later = row.status == SubscriptionStatus.SCHEDULED and paid
            if later and old.cancel_at_end:
                continue
            if old.external_id:
                _cancel(provider, old, at_period_end=later)
            old.cancel_at_end = True
            if not later:
                old.status, old.ended_at = SubscriptionStatus.ENDED, now
                if old.access_until and old.access_until > now:
                    old.access_until = now
            _audit(db, old, "billing.subscription_replaced", {"at_period_end": later})


def _cancel(provider: PaymentProvider, old: Subscription, *, at_period_end: bool) -> None:
    external_id = str(old.external_id)
    try:
        provider.cancel(external_id, at_period_end=at_period_end)
    except PaymentError as error:
        # It can be over already, for example if this job was interrupted after the request.
        if error.code != "provider_refused" or (
            provider.fetch(external_id).status != RemoteStatus.ENDED
        ):
            raise


def _audit(db: Session, row: Subscription, action: str, details: Mapping[str, object]) -> None:
    db.add(
        AuditLog(
            organization_id=row.organization_id,
            action=action,
            target_type="subscription",
            target_id=str(row.id),
            details=dict(details),
        )
    )


@celery_app.task(name=EVENT_TASK)
def process_event(event_id: str) -> None:
    key = uuid.UUID(event_id)
    with worker_session() as db:
        event = db.get(WebhookEvent, key)
        if event is None or event.status != "waiting" or event.provider != configured():
            return
        event.attempts += 1
        owner = db.execute(
            text("SELECT organization_id, id FROM subscription_owner(:provider, :id)"),
            {"provider": event.provider, "id": event.external_subscription_id},
        ).one_or_none()
    error = None
    if owner is not None:
        try:
            sync(owner.organization_id, owner.id)
        except PaymentError as failure:
            error = failure.code
    with worker_session() as db:
        event = db.get_one(WebhookEvent, key)
        event.error = error
        if error is None:
            event.status = "done" if owner is not None else "ignored"
            event.processed_at = datetime.now(UTC)
    if error:
        log.warning("billing_event_waits", event_id=event_id, error=error)


@celery_app.task(name="billing.reconcile", soft_time_limit=540, time_limit=600)
def reconcile() -> dict[str, int]:
    """Make up for events that failed or never came."""
    if configured() is None:
        return {"checked": 0}
    now = datetime.now(UTC)
    with worker_session() as db:
        waiting = db.scalars(
            select(WebhookEvent.id)
            .where(
                WebhookEvent.status == "waiting",
                WebhookEvent.received_at.between(now - RETRY_EVENTS, now - timedelta(minutes=1)),
            )
            .order_by(WebhookEvent.received_at)
            .limit(500)
        ).all()
        organizations = db.scalars(select(func.organization_ids())).all()
    for event_id in waiting:
        process_event(str(event_id))
    checked = failed = 0
    for org_id in organizations:
        with worker_session(org_id) as db:
            rows = db.scalars(
                select(Subscription).where(
                    Subscription.organization_id == org_id,
                    Subscription.status.in_(LIVE),
                    Subscription.external_id.is_not(None),
                )
            ).all()
        for row in rows:
            urgent = row.status in WATCHED or (row.access_until or now) <= now
            if row.synced_at and row.synced_at > now - (SOON if urgent else DAILY):
                continue
            checked += 1
            try:
                sync(org_id, row.id)
            except PaymentError as error:
                failed += 1
                log.error("reconcile_failed", organization_id=str(org_id), error=error.code)
    log.info("billing_reconciled", checked=checked, failed=failed)
    if failed:
        raise RuntimeError(f"{failed} subscriptions could not be checked")
    return {"checked": checked}


@celery_app.task(name="billing.record_usage")
def record_usage() -> None:
    """Keep the highest numbers of each day, for the usage report and for the platform."""
    today = datetime.now(UTC).date()
    with worker_session() as db:
        organizations = db.scalars(select(func.organization_ids())).all()
        db.execute(
            delete(WebhookEvent).where(WebhookEvent.received_at < datetime.now(UTC) - KEEP_EVENTS)
        )
    # Yesterday again, for the calls after the last run of that day.
    yesterday = today - timedelta(days=1)
    with Redis.from_url(
        get_settings().redis_url.get_secret_value(), decode_responses=True
    ) as redis:
        requests, late = (redis.hgetall(key_of(day)) for day in (today, yesterday))
    for org_id in organizations:
        with worker_session(org_id) as db:
            if str(org_id) in late:
                db.execute(
                    update(UsageRecord)
                    .where(UsageRecord.organization_id == org_id, UsageRecord.day == yesterday)
                    .values(
                        api_requests=func.greatest(UsageRecord.api_requests, int(late[str(org_id)]))
                    )
                )
            found = entitlements_now(db, org_id)
            query = insert(UsageRecord).values(
                organization_id=org_id,
                day=today,
                employees=db.scalar(employees_query(org_id)),
                storage_bytes=db.scalar(storage_query(org_id)),
                api_requests=int(requests.get(str(org_id), 0)),
                seats=found.seats,
                plan_name=found.plan_name,
            )
            new = query.excluded
            db.execute(
                query.on_conflict_do_update(
                    index_elements=["organization_id", "day"],
                    set_={
                        "employees": func.greatest(UsageRecord.employees, new.employees),
                        "storage_bytes": func.greatest(
                            UsageRecord.storage_bytes, new.storage_bytes
                        ),
                        "api_requests": func.greatest(UsageRecord.api_requests, new.api_requests),
                        "seats": new.seats,
                        "plan_name": new.plan_name,
                    },
                )
            )
