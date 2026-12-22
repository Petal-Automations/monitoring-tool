import uuid
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, Request, Response
from kombu.exceptions import OperationalError
from sqlalchemy import select
from starlette.concurrency import run_in_threadpool

from app.ai import service
from app.ai.models import AiInsight, AiSettings, InsightStatus
from app.ai.provider import PROVIDERS, configured
from app.ai.schemas import (
    AiSettingsOut,
    AiSettingsPatch,
    InsightDetail,
    InsightIn,
    InsightOut,
)
from app.ai.tasks import finish
from app.audit import service as audit
from app.auth.deps import DbSession, TenantContext, tenant_with
from app.billing.entitlements import entitlements_of
from app.core.config import get_settings
from app.core.errors import ApiError, forbidden, not_found
from app.core.logging import get_logger
from app.core.ratelimit import Limit, enforce
from app.organizations.permissions import Permission
from app.reports.service import EVERYONE
from app.worker.celery_app import celery_app

router = APIRouter(prefix="/ai", tags=["ai"])
log = get_logger(__name__)

AiManager = Annotated[TenantContext, Depends(tenant_with(Permission.AI_MANAGE))]
AiUser = Annotated[TenantContext, Depends(tenant_with(Permission.AI_USE))]

NEW_INSIGHTS = Limit("ai", 30, 3600)


async def _reader(tenant: AiUser) -> TenantContext:
    if Permission.ATTENDANCE_READ not in tenant.permissions:
        raise forbidden()
    return tenant


Reader = Annotated[TenantContext, Depends(_reader)]


async def _settings_out(db: DbSession, tenant: TenantContext) -> AiSettingsOut:
    row = await db.get(AiSettings, tenant.org_id)
    provider, settings = configured(), get_settings()
    return AiSettingsOut(
        provider=provider,
        provider_name=PROVIDERS[provider].title if provider else None,
        model=settings.ai_model if provider else None,
        enabled=provider is not None and row is not None and row.allowed_provider == provider,
        share_usage_names=row is not None and row.share_usage_names,
        tokens_this_month=await service.tokens_used(db, tenant.org_id),
        tokens_per_month=service.tokens_allowed(await entitlements_of(db, tenant.org_id)),
    )


@router.get("/settings")
async def get_ai_settings(db: DbSession, tenant: AiUser) -> AiSettingsOut:
    return await _settings_out(db, tenant)


@router.patch("/settings")
async def change_ai_settings(
    body: AiSettingsPatch, request: Request, db: DbSession, tenant: AiManager
) -> AiSettingsOut:
    """Allow or stop sending numbers to the provider that this server uses."""
    provider = configured()
    if body.enabled and provider is None:
        raise ApiError(503, "ai_unavailable", "No AI provider is set up on this server.")
    row = await db.get(AiSettings, tenant.org_id, with_for_update=True)
    if row is None:
        row = AiSettings(organization_id=tenant.org_id, share_usage_names=False)
        db.add(row)
    wanted: dict[str, object] = {}
    if body.enabled is not None:
        wanted["allowed_provider"] = provider if body.enabled else None
    if body.share_usage_names is not None:
        wanted["share_usage_names"] = body.share_usage_names
    changes: dict[str, object] = {}
    for field, value in wanted.items():
        if getattr(row, field) != value:
            changes[field] = {"from": getattr(row, field), "to": value}
            setattr(row, field, value)
    if changes:
        audit.record(
            db,
            request,
            "ai.settings_updated",
            actor_id=tenant.user.id,
            org_id=tenant.org_id,
            target_type="organization",
            target_id=tenant.org_id,
            details=changes,
        )
    await db.flush()
    return await _settings_out(db, tenant)


@router.get("/insights")
async def list_insights(db: DbSession, tenant: Reader) -> list[InsightOut]:
    """The caller's own summaries and questions, newest first. They are deleted after 30 days."""
    rows = await db.scalars(
        select(AiInsight)
        .where(
            AiInsight.organization_id == tenant.org_id,
            AiInsight.user_id == tenant.user.id,
            AiInsight.expires_at > datetime.now(UTC),
        )
        .order_by(AiInsight.created_at.desc(), AiInsight.id)
        .limit(100)
    )
    return [InsightOut.model_validate(row) for row in rows]


@router.post("/insights", status_code=202)
async def request_insight(
    body: InsightIn, request: Request, tasks: BackgroundTasks, db: DbSession, tenant: Reader
) -> InsightOut:
    """Ask a question or start a summary. The answer is made in the background."""
    await service.assert_enabled(db, tenant)
    if body.summary:
        body.summary.scope()  # Refuses an impossible range.
    await enforce(NEW_INSIGHTS, f"{tenant.org_id}:{tenant.user.id}")
    now = datetime.now(UTC)
    insight = AiInsight(
        id=uuid.uuid4(),
        organization_id=tenant.org_id,
        user_id=tenant.user.id,
        kind="question" if body.question else "summary",
        question=body.question,
        filters=body.summary.model_dump(mode="json") if body.summary else None,
        status=InsightStatus.WAITING,
        provider=configured(),
        created_at=now,
        expires_at=now + service.KEEP,
    )
    db.add(insight)
    # The audit log says that something was sent, and leaves the question to the person who asked.
    _record(db, request, tenant, "ai.requested", insight)
    await db.flush()
    # Runs after the commit, so the worker finds the row.
    tasks.add_task(_start, tenant.org_id, insight.id)
    return InsightOut.model_validate(insight)


async def _start(org_id: uuid.UUID, insight_id: uuid.UUID) -> None:
    try:
        await run_in_threadpool(
            celery_app.send_task,
            service.INSIGHT_TASK,
            args=[str(org_id), str(insight_id)],
            retry=False,
        )
    except OperationalError as error:
        log.error("insight_enqueue_failed", exc_info=error)
        await run_in_threadpool(finish, org_id, insight_id, "unavailable")


async def _own(db: DbSession, tenant: TenantContext, insight_id: uuid.UUID) -> AiInsight:
    insight: AiInsight | None = await db.scalar(
        select(AiInsight).where(
            AiInsight.id == insight_id,
            AiInsight.organization_id == tenant.org_id,
            AiInsight.user_id == tenant.user.id,
            AiInsight.expires_at > datetime.now(UTC),
        )
    )
    if insight is None:
        raise not_found("The summary")
    return insight


@router.get("/insights/{insight_id}")
async def get_insight(insight_id: uuid.UUID, db: DbSession, tenant: Reader) -> InsightDetail:
    """The statements with their numbers. The caller's rights are checked again."""
    insight = await _own(db, tenant, insight_id)
    if insight.result and await service.access_of(db, tenant) not in (EVERYONE, insight.scope):
        raise ApiError(403, "scope_changed", "What you can see has changed. Ask again.")
    return InsightDetail.model_validate(insight)


@router.delete("/insights/{insight_id}", status_code=204)
async def delete_insight(
    insight_id: uuid.UUID, request: Request, db: DbSession, tenant: Reader
) -> Response:
    insight = await _own(db, tenant, insight_id)
    if insight.status in (InsightStatus.WAITING, InsightStatus.RUNNING):
        raise ApiError(409, "not_ready", "Wait until this is finished.")
    _record(db, request, tenant, "ai.deleted", insight)
    await db.delete(insight)
    return Response(status_code=204)


def _record(
    db: DbSession, request: Request, tenant: TenantContext, action: str, insight: AiInsight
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
            **{key: value for key, value in (insight.filters or {}).items() if value},
        },
    )
