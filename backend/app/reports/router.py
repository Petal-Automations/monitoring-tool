import uuid
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, Request, Response
from kombu.exceptions import OperationalError
from sqlalchemy import select
from starlette.concurrency import run_in_threadpool

from app.audit import service as audit
from app.auth.deps import DbSession, TenantContext, tenant_with
from app.billing.entitlements import assert_feature
from app.billing.models import Feature
from app.core.errors import ApiError, not_found
from app.core.logging import get_logger
from app.core.ratelimit import Limit, enforce
from app.core.storage import get_storage, is_configured, unavailable
from app.organizations.permissions import Permission
from app.reports import service
from app.reports.models import ReportJob, ReportStatus
from app.reports.schemas import DownloadOut, Filters, ReportIn, ReportKind, ReportOut
from app.reports.tasks import fail
from app.worker.celery_app import celery_app

router = APIRouter(prefix="/reports", tags=["reports"])
log = get_logger(__name__)

Reader = Annotated[TenantContext, Depends(tenant_with(Permission.REPORTS_CREATE))]

NEW_REPORTS = Limit("reports", 30, 3600)


@router.get("")
async def list_reports(db: DbSession, tenant: Reader) -> list[ReportOut]:
    """The caller's own reports, newest first. Files are deleted after seven days."""
    rows = await db.scalars(
        select(ReportJob)
        .where(
            ReportJob.organization_id == tenant.org_id,
            ReportJob.user_id == tenant.user.id,
            ReportJob.expires_at > datetime.now(UTC),
        )
        .order_by(ReportJob.created_at.desc(), ReportJob.id)
        .limit(100)
    )
    return [ReportOut.model_validate(row) for row in rows]


@router.post("", status_code=202)
async def request_report(
    body: ReportIn, request: Request, tasks: BackgroundTasks, db: DbSession, tenant: Reader
) -> ReportOut:
    """Start a report. It is made in the background, with the data that the caller can see."""
    if not is_configured():
        raise unavailable()
    service.assert_may(tenant, body.kind)
    await assert_feature(db, tenant.org_id, Feature.REPORTS)
    body_filters = Filters(**body.model_dump(exclude={"kind", "format"}))
    body_filters.scope()  # Refuses an impossible range.
    await enforce(NEW_REPORTS, f"{tenant.org_id}:{tenant.user.id}")
    now = datetime.now(UTC)
    job = ReportJob(
        id=uuid.uuid4(),
        organization_id=tenant.org_id,
        user_id=tenant.user.id,
        kind=body.kind,
        format=body.format,
        filters=body_filters.model_dump(mode="json"),
        status=ReportStatus.WAITING,
        created_at=now,
        expires_at=now + service.KEEP,
    )
    db.add(job)
    _record(db, request, tenant, "report.created", job)
    await db.flush()
    # Runs after the commit, so the worker finds the row.
    tasks.add_task(_start, tenant.org_id, job.id)
    return ReportOut.model_validate(job)


async def _start(org_id: uuid.UUID, job_id: uuid.UUID) -> None:
    try:
        await run_in_threadpool(
            celery_app.send_task, service.REPORT_TASK, args=[str(org_id), str(job_id)], retry=False
        )
    except OperationalError as error:
        log.error("report_enqueue_failed", exc_info=error)
        await run_in_threadpool(fail, org_id, job_id, "unavailable")


async def _own(db: DbSession, tenant: TenantContext, report_id: uuid.UUID) -> ReportJob:
    job: ReportJob | None = await db.scalar(
        select(ReportJob).where(
            ReportJob.id == report_id,
            ReportJob.organization_id == tenant.org_id,
            ReportJob.user_id == tenant.user.id,
            ReportJob.expires_at > datetime.now(UTC),
        )
    )
    if job is None:
        raise not_found("The report")
    return job


@router.post("/{report_id}/download")
async def download_report(
    report_id: uuid.UUID, request: Request, db: DbSession, tenant: Reader
) -> DownloadOut:
    """An address that works for one minute. The caller's rights are checked again."""
    job = await _own(db, tenant, report_id)
    if job.status != ReportStatus.READY or job.storage_key is None:
        raise ApiError(409, "not_ready", "This report is not ready.")
    service.assert_may(tenant, ReportKind(job.kind))
    current = await service.scope_of(db, tenant)
    if current not in (service.EVERYONE, job.scope):
        raise ApiError(
            403, "scope_changed", "The teams that you can see have changed. Make a new report."
        )
    url = get_storage().sign_download(
        job.storage_key, seconds=service.DOWNLOAD_SECONDS, file_name=service.file_name(job)
    )
    _record(db, request, tenant, "report.downloaded", job)
    return DownloadOut(url=url)


@router.delete("/{report_id}", status_code=204)
async def delete_report(
    report_id: uuid.UUID, request: Request, db: DbSession, tenant: Reader
) -> Response:
    job = await _own(db, tenant, report_id)
    if job.status in (ReportStatus.WAITING, ReportStatus.RUNNING):
        raise ApiError(409, "not_ready", "Wait until this report is finished.")
    key = job.storage_key
    _record(db, request, tenant, "report.deleted", job)
    await db.delete(job)
    await db.flush()
    if key:
        await run_in_threadpool(get_storage().delete, [key])
    return Response(status_code=204)


def _record(
    db: DbSession, request: Request, tenant: TenantContext, action: str, job: ReportJob
) -> None:
    audit.record(
        db,
        request,
        action,
        actor_id=tenant.user.id,
        org_id=tenant.org_id,
        target_type="report",
        target_id=job.id,
        details={
            "kind": job.kind,
            "format": job.format,
            **{key: value for key, value in job.filters.items() if value},
        },
    )
