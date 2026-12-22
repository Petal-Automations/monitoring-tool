"""Reports and AI summaries that are made again and again.

A schedule never has rights of its own. Each run asks for the report in the name of its owner, with
the rights, the plan and the consent of that moment.
"""

import asyncio
import uuid
from datetime import UTC, date, datetime, time, timedelta
from typing import Annotated, Literal, Self
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, ConfigDict, model_validator
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai import service as ai
from app.audit import service as audit
from app.auth.deps import DbSession, TenantContext, tenant_with
from app.billing.entitlements import assert_feature
from app.billing.models import Feature
from app.core.db import worker_session
from app.core.errors import ApiError, forbidden, not_found
from app.core.logging import get_logger
from app.organizations.models import OrganizationMembership, OrganizationSettings
from app.organizations.permissions import Permission
from app.reports import service
from app.reports.models import ReportSchedule
from app.reports.schemas import Filters, Format, ReportKind
from app.structure.models import Department, Team
from app.structure.service import owned
from app.worker.celery_app import celery_app
from app.worker.tenant import acting_for

log = get_logger(__name__)
router = APIRouter(prefix="/report-schedules", tags=["reports"])

Reader = Annotated[TenantContext, Depends(tenant_with(Permission.REPORTS_CREATE))]
Period = Literal["day", "week", "month"]

SUMMARY = "ai_summary"
MOST = 20
# In the organization's time zone.
RUN_AT = time(6)


class ReportScheduleIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: ReportKind | Literal["ai_summary"]
    # An AI summary is read in the application, so it has no format.
    format: Format | None = None
    # The day, week or month before each run.
    period: Period
    team_id: uuid.UUID | None = None
    department_id: uuid.UUID | None = None

    @model_validator(mode="after")
    def _format_for_files(self) -> Self:
        if (self.kind == SUMMARY) != (self.format is None):
            raise ValueError("a report needs a format, and an AI summary has none")
        return self


class ReportScheduleOut(ReportScheduleIn):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    next_run_at: datetime
    last_run_at: datetime | None
    # Why the last run made nothing, such as "permission_denied".
    last_error: str | None


def next_run(period: str, zone: ZoneInfo, week_start: int, after: datetime) -> datetime:
    """The first moment after ``after`` at which such a schedule runs."""
    day = after.astimezone(zone).date()
    while True:
        due = (
            period == "day"
            or (period == "week" and day.weekday() == week_start)
            or (period == "month" and day.day == 1)
        )
        moment = datetime.combine(day, RUN_AT, zone)
        if due and moment > after:
            return moment.astimezone(UTC)
        day += timedelta(days=1)


def days_before(period: str, day: date) -> tuple[date, date]:
    last = day - timedelta(days=1)
    if period == "day":
        return last, last
    if period == "week":
        return day - timedelta(days=7), last
    return last.replace(day=1), last


async def _assert_may(db: AsyncSession, tenant: TenantContext, kind: str) -> None:
    if kind == SUMMARY:
        if not tenant.permissions.issuperset(ai.NEEDED):
            raise forbidden()
        await ai.assert_enabled(db, tenant)
    else:
        service.assert_may(tenant, ReportKind(kind))
        await assert_feature(db, tenant.org_id, Feature.REPORTS)


@router.get("")
async def list_schedules(db: DbSession, tenant: Reader) -> list[ReportScheduleOut]:
    """The caller's own schedules."""
    rows = await db.scalars(
        select(ReportSchedule)
        .where(
            ReportSchedule.organization_id == tenant.org_id,
            ReportSchedule.user_id == tenant.user.id,
        )
        .order_by(ReportSchedule.created_at, ReportSchedule.id)
    )
    return [ReportScheduleOut.model_validate(row) for row in rows]


@router.post("", status_code=201)
async def create_schedule(
    body: ReportScheduleIn, request: Request, db: DbSession, tenant: Reader
) -> ReportScheduleOut:
    await _assert_may(db, tenant, body.kind)
    if body.team_id:
        await owned(db, Team, tenant.org_id, body.team_id)
    if body.department_id:
        await owned(db, Department, tenant.org_id, body.department_id)
    count = await db.scalar(
        select(func.count())
        .select_from(ReportSchedule)
        .where(
            ReportSchedule.organization_id == tenant.org_id,
            ReportSchedule.user_id == tenant.user.id,
        )
    )
    if (count or 0) >= MOST:
        raise ApiError(409, "too_many_schedules", f"You can have at most {MOST} schedules.")
    settings = await db.get_one(OrganizationSettings, tenant.org_id)
    now = datetime.now(UTC)
    row = ReportSchedule(
        id=uuid.uuid4(),
        organization_id=tenant.org_id,
        user_id=tenant.user.id,
        **body.model_dump(),
        next_run_at=next_run(body.period, ZoneInfo(settings.timezone), settings.week_start, now),
        created_at=now,
    )
    db.add(row)
    _record(db, request, tenant, "report.schedule_created", row)
    await db.flush()
    return ReportScheduleOut.model_validate(row)


@router.delete("/{schedule_id}", status_code=204)
async def delete_schedule(
    schedule_id: uuid.UUID, request: Request, db: DbSession, tenant: Reader
) -> Response:
    row = await db.scalar(
        select(ReportSchedule).where(
            ReportSchedule.id == schedule_id,
            ReportSchedule.organization_id == tenant.org_id,
            ReportSchedule.user_id == tenant.user.id,
        )
    )
    if row is None:
        raise not_found("The schedule")
    _record(db, request, tenant, "report.schedule_deleted", row)
    await db.delete(row)
    return Response(status_code=204)


def _record(
    db: AsyncSession, request: Request, tenant: TenantContext, action: str, row: ReportSchedule
) -> None:
    audit.record(
        db,
        request,
        action,
        actor_id=tenant.user.id,
        org_id=tenant.org_id,
        target_type="report_schedule",
        target_id=row.id,
        details={"kind": row.kind, "period": row.period},
    )


@celery_app.task(name="schedules.run")
def run_schedules() -> dict[str, int]:
    with worker_session() as db:
        organizations = db.scalars(select(func.organizations_with_due_schedules())).all()
    made = failed = 0
    for org_id in organizations:
        for row, planned in _claim(org_id):
            error = None
            try:
                task, job_id = asyncio.run(_ask(row, planned))
                celery_app.send_task(task, args=[str(org_id), str(job_id)], retry=False)
            except ApiError as refused:
                error = refused.code
            except Exception as unexpected:
                error = "internal_error"
                log.error("schedule_failed", schedule_id=str(row.id), exc_info=unexpected)
            made, failed = made + (error is None), failed + (error is not None)
            with worker_session(org_id) as db:
                current = db.get(ReportSchedule, row.id)
                if current is not None:
                    current.last_error = error
    if made or failed:
        log.info("schedules_run", made=made, failed=failed)
    return {"made": made, "failed": failed}


def _claim(org_id: uuid.UUID) -> list[tuple[ReportSchedule, date]]:
    """Move due schedules on before they run, so that a crash skips one instead of repeating it."""
    now = datetime.now(UTC)
    found = []
    with worker_session(org_id) as db:
        settings = db.get_one(OrganizationSettings, org_id)
        zone = ZoneInfo(settings.timezone)
        members = set(
            db.scalars(
                select(OrganizationMembership.user_id).where(
                    OrganizationMembership.organization_id == org_id
                )
            )
        )
        rows = db.scalars(
            select(ReportSchedule)
            .where(ReportSchedule.organization_id == org_id, ReportSchedule.next_run_at <= now)
            .order_by(ReportSchedule.next_run_at)
            .with_for_update(skip_locked=True)
        ).all()
        for row in rows:
            if row.user_id not in members:
                db.delete(row)
                continue
            # The planned day counts, also if the server was down at that moment.
            found.append((row, row.next_run_at.astimezone(zone).date()))
            row.last_run_at = now
            row.next_run_at = next_run(row.period, zone, settings.week_start, now)
    return found


async def _ask(row: ReportSchedule, planned: date) -> tuple[str, uuid.UUID]:
    first, last = days_before(row.period, planned)
    if row.kind == ReportKind.DEVICES:
        # It shows one moment, which is now.
        first = last = planned
    filters = Filters(
        first_day=first, last_day=last, team_id=row.team_id, department_id=row.department_id
    )
    async with acting_for(row.user_id, row.organization_id, Permission.REPORTS_CREATE) as (
        db,
        tenant,
    ):
        await _assert_may(db, tenant, row.kind)
        if row.format is None:
            task, job_id = ai.INSIGHT_TASK, (await ai.create(db, tenant, None, None, filters)).id
        else:
            job = await service.create(db, tenant, None, ReportKind(row.kind), row.format, filters)
            task, job_id = service.REPORT_TASK, job.id
        await db.commit()
    return task, job_id
