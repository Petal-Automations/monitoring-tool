import asyncio
import time
import uuid
from collections import Counter, defaultdict
from collections.abc import Awaitable, Iterable
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from sqlalchemy import ARRAY, UUID, bindparam, func, select, text
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from app.admin.models import JobRun, SupportAccess
from app.admin.schemas import (
    Health,
    Income,
    Job,
    Overview,
    Part,
    PlanState,
    Queue,
    SupportOut,
    Totals,
)
from app.auth.models import User
from app.billing.entitlements import access_end, decide, state_of
from app.billing.models import (
    Interval,
    PlanPrice,
    Subscription,
    SubscriptionPlan,
    SubscriptionStatus,
    WebhookEvent,
)
from app.core.config import get_settings
from app.core.logging import get_logger
from app.core.redis import get_redis
from app.core.storage import get_storage, is_configured
from app.worker.runs import regular_jobs

log = get_logger(__name__)

QUEUES = ("default", "reports", "ai")
LATE = 3


async def subscriptions_of(
    db: AsyncSession, organizations: Iterable[uuid.UUID] | None
) -> list[Subscription]:
    query = text("SELECT * FROM admin_subscriptions(:ids)").bindparams(
        bindparam(
            "ids", None if organizations is None else list(organizations), type_=ARRAY(UUID())
        )
    )
    return list(await db.scalars(select(Subscription).from_statement(query)))


async def plan_states(
    db: AsyncSession, rows: list[Subscription], organizations: Iterable[uuid.UUID]
) -> dict[uuid.UUID, PlanState]:
    plans = {p.id: p for p in await db.scalars(select(SubscriptionPlan))}
    grouped: dict[uuid.UUID, list[tuple[Subscription, SubscriptionPlan]]] = defaultdict(list)
    for row in rows:
        if row.access_until is not None:
            grouped[row.organization_id].append((row, plans[row.plan_id]))
    now = datetime.now(UTC)
    states = {}
    for org_id in organizations:
        allowed = decide(grouped[org_id], now)
        current = next((r for r, _ in grouped[org_id] if r.id == allowed.subscription_id), None)
        states[org_id] = PlanState(
            status=state_of(allowed, current),
            plan_name=allowed.plan_name,
            seats=allowed.seats,
            access_until=current.access_until if current else None,
        )
    return states


async def overview(db: AsyncSession) -> Overview:
    totals = (await db.execute(text("SELECT * FROM admin_totals()"))).one()
    rows = await subscriptions_of(db, None)
    states = await plan_states(db, rows, {row.organization_id for row in rows})
    prices = {p.id: p for p in await db.scalars(select(PlanPrice))}
    income: Counter[str] = Counter()
    now = datetime.now(UTC)
    for row in rows:
        end = access_end(row)
        if row.status != SubscriptionStatus.ACTIVE or not row.price_id or not end or end <= now:
            continue
        price = prices[row.price_id]
        months = 12 if price.interval == Interval.YEAR else 1
        income[price.currency] += round(price.amount * row.seats / months)
    return Overview(
        totals=Totals.model_validate(totals),
        plans=dict(Counter(state.status for state in states.values())),
        monthly_income=[Income(currency=c, amount=a) for c, a in sorted(income.items())],
    )


def support_status(access: SupportAccess, now: datetime) -> Literal["waiting", "open", "ended"]:
    if access.ended_at or (access.expires_at or access.answer_until) <= now:
        return "ended"
    return "open" if access.approved_at else "waiting"


async def support_list(db: AsyncSession, org_id: uuid.UUID) -> list[SupportOut]:
    """The context of this organization has to be set."""
    now = datetime.now(UTC)
    rows = await db.execute(
        select(SupportAccess, User.full_name)
        .join(User, User.id == SupportAccess.requested_by)
        .where(SupportAccess.organization_id == org_id)
        .order_by(SupportAccess.created_at.desc())
        .limit(50)
    )
    return [
        SupportOut(
            id=access.id,
            organization_id=org_id,
            requested_by=name,
            reason=access.reason,
            hours=access.hours,
            status=support_status(access, now),
            created_at=access.created_at,
            expires_at=access.expires_at,
        )
        for access, name in rows
    ]


async def _measure(name: Literal["database", "redis", "storage"], check: Awaitable[Any]) -> Part:
    begun = time.monotonic()
    try:
        await asyncio.wait_for(check, timeout=5)
    except Exception as error:
        log.error("health_check_failed", part=name, exc_info=error)
        return Part(name=name, status="unavailable", milliseconds=None)
    return Part(name=name, status="ok", milliseconds=round((time.monotonic() - begun) * 1000, 1))


def job_status(
    run: JobRun | None, every: int, now: datetime
) -> Literal["ok", "late", "failed", "never"]:
    if run is None:
        return "never"
    if run.failed_at and (run.succeeded_at is None or run.failed_at > run.succeeded_at):
        return "failed"
    last = run.succeeded_at or run.started_at
    return "late" if now - last > timedelta(seconds=LATE * every) else "ok"


async def health(db: AsyncSession) -> Health:
    settings, now = get_settings(), datetime.now(UTC)
    # One after the other, so that they do not measure each other.
    parts = [
        await _measure("database", db.execute(text("SELECT 1"))),
        await _measure("redis", get_redis().ping()),
        await _measure("storage", run_in_threadpool(get_storage().check))
        if is_configured()
        else Part(name="storage", status="not_set_up", milliseconds=None),
    ]
    queues = []
    if parts[1].status == "ok" and settings.celery_broker_url is None:
        queues = [Queue(name=q, waiting=await get_redis().llen(q)) for q in QUEUES]
    runs = {run.name: run for run in await db.scalars(select(JobRun))}
    totals = (await db.execute(text("SELECT * FROM admin_totals()"))).one()
    waiting = await db.scalar(
        select(func.count())
        .select_from(WebhookEvent)
        .where(
            WebhookEvent.status == "waiting",
            WebhookEvent.received_at < now - timedelta(minutes=10),
        )
    )
    return Health(
        release=settings.release,
        environment=settings.environment,
        parts=parts,
        queues=queues,
        jobs=[
            Job(
                name=name,
                every_seconds=every,
                status=job_status(run := runs.get(name), every, now),
                started_at=run.started_at if run else None,
                succeeded_at=run.succeeded_at if run else None,
                error=run.error if run else None,
            )
            for name, every in sorted(regular_jobs().items())
        ],
        waiting_emails=totals.waiting_emails,
        failed_emails=totals.failed_emails,
        waiting_payments=waiting or 0,
        ai_provider=settings.ai_provider,
        billing_provider=settings.billing_provider,
        trial_days=settings.trial_days,
    )
