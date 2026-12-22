import hashlib
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.deps import TenantContext
from app.core.errors import ApiError
from app.employees.models import Employee, EmployeeStatus
from app.organizations.permissions import Permission
from app.reports.models import ReportJob
from app.reports.schemas import ReportKind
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


def key_for(job: ReportJob) -> str:
    return f"organizations/{job.organization_id}/reports/{job.id}.{job.format}"


def file_name(job: ReportJob) -> str:
    days = f"{job.filters['first_day']}_{job.filters['last_day']}"
    return f"workpulse_{job.kind}_{days}.{job.format}"
