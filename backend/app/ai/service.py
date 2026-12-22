import hashlib
import uuid
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from fastapi import Request
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session

from app.ai.models import AiInsight, AiSettings, AiUsage, InsightStatus
from app.ai.provider import PROVIDERS, Tokens, configured
from app.audit import service as audit
from app.auth.deps import TenantContext
from app.billing.entitlements import Entitlements, assert_feature
from app.billing.models import Feature
from app.core.config import get_settings
from app.core.errors import ApiError
from app.notifications.service import notify
from app.organizations.models import OrganizationSettings
from app.organizations.permissions import Permission
from app.reports.schemas import Filters
from app.reports.service import EVERYONE, scope_of

INSIGHT_TASK = "ai.make"
KEEP = timedelta(days=30)
NEEDED = (Permission.AI_USE, Permission.ATTENDANCE_READ)


async def assert_enabled(db: AsyncSession, tenant: TenantContext) -> AiSettings:
    """Nothing is sent before the organization has agreed to the provider that is in use now."""
    provider = configured()
    if provider is None:
        raise ApiError(503, "ai_unavailable", "No AI provider is set up on this server.")
    settings = await db.get(AiSettings, tenant.org_id)
    if settings is None or settings.allowed_provider != provider:
        raise ApiError(403, "ai_disabled", "Your organization has not turned AI on.")
    allowed = tokens_allowed(await assert_feature(db, tenant.org_id, Feature.AI))
    if await tokens_used(db, tenant.org_id) >= allowed:
        raise ApiError(429, "ai_limit", "The AI allowance of your organization is used up.")
    return settings


async def create(
    db: AsyncSession,
    tenant: TenantContext,
    request: Request | None,
    question: str | None,
    summary: Filters | None,
) -> AiInsight:
    """Add a question or a summary. Without a request, a schedule asks for the person."""
    await assert_enabled(db, tenant)
    now = datetime.now(UTC)
    insight = AiInsight(
        id=uuid.uuid4(),
        organization_id=tenant.org_id,
        user_id=tenant.user.id,
        kind="question" if question else "summary",
        question=question,
        filters=summary.model_dump(mode="json") if summary else None,
        scheduled=request is None,
        status=InsightStatus.WAITING,
        provider=configured(),
        created_at=now,
        expires_at=now + KEEP,
    )
    db.add(insight)
    # The audit log says that something was sent, and leaves the question to the person who asked.
    record(db, request, tenant, "ai.requested", insight)
    await db.flush()
    return insight


def record(
    db: AsyncSession,
    request: Request | None,
    tenant: TenantContext,
    action: str,
    insight: AiInsight,
) -> None:
    audit.record(
        db,
        request,
        action,
        actor_id=tenant.user.id,
        org_id=tenant.org_id,
        target_type="ai_insight",
        target_id=insight.id,
        details={
            "kind": insight.kind,
            "provider": insight.provider,
            **({"scheduled": True} if insight.scheduled else {}),
            **{key: value for key, value in (insight.filters or {}).items() if value},
        },
    )


def tell(db: Session, insight: AiInsight) -> None:
    """Say that a scheduled summary is finished."""
    if not insight.scheduled or insight.filters is None:
        return
    notify(
        db,
        insight.organization_id,
        "report_ready",
        {
            "report": "ai_summary",
            "first_day": insight.filters["first_day"],
            "last_day": insight.filters["last_day"],
            "failed": insight.status == InsightStatus.FAILED,
        },
        key=f"insight:{insight.id}",
        only=[insight.user_id],
    )


def tokens_allowed(plan: Entitlements) -> int:
    """The allowance of the plan, up to the limit of this server."""
    most = get_settings().ai_tokens_per_month
    return most if plan.ai_tokens is None else min(most, plan.ai_tokens)


async def agreed_provider(db: AsyncSession, org_id: uuid.UUID) -> str | None:
    """The title of the provider in use, if the organization agreed to it."""
    provider, settings = configured(), await db.get(AiSettings, org_id)
    if provider is None or settings is None or settings.allowed_provider != provider:
        return None
    return PROVIDERS[provider].title


def this_month() -> date:
    return datetime.now(UTC).date().replace(day=1)


async def tokens_used(db: AsyncSession, org_id: uuid.UUID) -> int:
    row = await db.get(AiUsage, (org_id, this_month()), populate_existing=True)
    return row.input_tokens + row.output_tokens if row else 0


def add_usage(db: Session, org_id: uuid.UUID, tokens: Tokens) -> None:
    query = insert(AiUsage).values(
        organization_id=org_id,
        month=this_month(),
        input_tokens=tokens.input,
        output_tokens=tokens.output,
    )
    db.execute(
        query.on_conflict_do_update(
            index_elements=["organization_id", "month"],
            set_={
                "input_tokens": AiUsage.input_tokens + query.excluded.input_tokens,
                "output_tokens": AiUsage.output_tokens + query.excluded.output_tokens,
            },
        )
    )


async def access_of(db: AsyncSession, tenant: TenantContext) -> str:
    """Whom and what the person can see now. Someone who sees everything is always ``EVERYONE``."""
    scope = await scope_of(db, tenant)
    activity = Permission.ACTIVITY_READ in tenant.permissions
    if scope == EVERYONE and activity:
        return EVERYONE
    return hashlib.sha256(f"{scope} {activity}".encode()).hexdigest()


async def today_for(db: AsyncSession, tenant: TenantContext, now: datetime) -> tuple[date, int]:
    """The day in the organization's time zone, and the day on which its week starts."""
    settings = await db.get_one(OrganizationSettings, tenant.org_id)
    return now.astimezone(ZoneInfo(settings.timezone)).date(), settings.week_start
