import hashlib
import uuid
from datetime import UTC, datetime, timedelta

from fastapi import Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session

from app.audit import service as audit
from app.auth.deps import TenantContext
from app.billing.entitlements import assert_feature
from app.billing.models import Feature
from app.core.errors import ApiError
from app.core.storage import is_configured, unavailable
from app.employees.models import Employee, EmployeeStatus
from app.notifications.service import notify
from app.organizations.permissions import Permission
from app.reports.models import ReportJob, ReportStatus
from app.reports.schemas import Filters, ReportKind
from app.reports.tables import REPORTS
from app.structure.models import TeamLead

REPORT_TASK = "reports.make"
KEEP = timedelta(days=7)
DOWNLOAD_SECONDS = 60
EVERYONE = "everyone"


def assert_may(tenant: TenantContext, kind: ReportKind) -> None:
    """A report shows nothing that its reader could not open in the application."""
    if REPORTS[kind][0] not in tenant.permissions:
        raise ApiError(403, "permission_denied", "You may not see the data in this report.")


async def scope_of(db: AsyncSession, tenant: TenantContext) -> str:
    """Whom the person can see now: everyone, or a digest of the teams that they lead."""
    if Permission.EMPLOYEES_READ_ALL in tenant.permissions:
        return EVERYONE
    teams = await db.scalars(
        select(TeamLead.team_id)
        .join(Employee, Employee.id == TeamLead.employee_id)
        .where(
            Employee.organization_id == tenant.org_id,
            Employee.user_id == tenant.user.id,
            Employee.status == EmployeeStatus.ACTIVE,
        )
    )
    return hashlib.sha256(" ".join(sorted(map(str, teams))).encode()).hexdigest()


async def create(
    db: AsyncSession,
    tenant: TenantContext,
    request: Request | None,
    kind: ReportKind,
    file_format: str,
    filters: Filters,
) -> ReportJob:
    """Add a report. Without a request, a schedule asks for it on behalf of the person."""
    if not is_configured():
        raise unavailable()
    assert_may(tenant, kind)
    await assert_feature(db, tenant.org_id, Feature.REPORTS)
    now = datetime.now(UTC)
    job = ReportJob(
        id=uuid.uuid4(),
        organization_id=tenant.org_id,
        user_id=tenant.user.id,
        kind=kind,
        format=file_format,
        filters=filters.model_dump(mode="json"),
        scheduled=request is None,
        status=ReportStatus.WAITING,
        created_at=now,
        expires_at=now + KEEP,
    )
    db.add(job)
    record(db, request, tenant, "report.created", job)
    await db.flush()
    return job


def record(
    db: AsyncSession, request: Request | None, tenant: TenantContext, action: str, job: ReportJob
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
            **({"scheduled": True} if job.scheduled else {}),
            **{key: value for key, value in job.filters.items() if value},
        },
    )


def tell(db: Session, job: ReportJob) -> None:
    """Say that a scheduled report is finished. Whoever asked for one now is watching the page."""
    if not job.scheduled:
        return
    notify(
        db,
        job.organization_id,
        "report_ready",
        {
            "report": job.kind,
            "first_day": job.filters["first_day"],
            "last_day": job.filters["last_day"],
            "failed": job.status == ReportStatus.FAILED,
        },
        key=f"report:{job.id}",
        only=[job.user_id],
    )


def key_for(job: ReportJob) -> str:
    return f"organizations/{job.organization_id}/reports/{job.id}.{job.format}"


def file_name(job: ReportJob) -> str:
    days = f"{job.filters['first_day']}_{job.filters['last_day']}"
    return f"workpulse_{job.kind}_{days}.{job.format}"
