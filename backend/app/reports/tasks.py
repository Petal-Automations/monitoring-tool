import asyncio
import tempfile
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from billiard.exceptions import SoftTimeLimitExceeded

from app.core.db import worker_session
from app.core.errors import ApiError
from app.core.logging import get_logger
from app.core.storage import get_storage
from app.organizations.permissions import Permission
from app.reports import service
from app.reports.files import WRITERS
from app.reports.models import ReportJob, ReportStatus
from app.reports.schemas import Filters, ReportKind
from app.reports.tables import describe_days, make_table
from app.worker.celery_app import RETRY_WHEN_UNAVAILABLE, celery_app
from app.worker.tenant import acting_for

log = get_logger(__name__)

SOFT_LIMIT = 840


def fail(org_id: uuid.UUID, job_id: uuid.UUID, error: str) -> None:
    with worker_session(org_id) as db:
        job = db.get(ReportJob, job_id)
        if job is not None:
            job.status, job.error = ReportStatus.FAILED, error
            job.finished_at = datetime.now(UTC)
            service.tell(db, job)


@celery_app.task(
    name=service.REPORT_TASK,
    bind=True,
    soft_time_limit=SOFT_LIMIT,
    time_limit=SOFT_LIMIT + 60,
    **RETRY_WHEN_UNAVAILABLE,
)
def make_report(self: Any, organization_id: str, report_id: str) -> None:
    org_id, job_id = uuid.UUID(organization_id), uuid.UUID(report_id)
    with worker_session(org_id) as db:
        job = db.get(ReportJob, job_id)
        # A running one is here again if its worker crashed or could not store the file.
        if job is None or job.status not in (ReportStatus.WAITING, ReportStatus.RUNNING):
            return
        job.status = ReportStatus.RUNNING
    try:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "report"
            rows, scope = asyncio.run(_write(job, path))
            key = service.key_for(job)
            get_storage().put_file(key, path, content_type=WRITERS[job.format][1])
            size = path.stat().st_size
    except ApiError as error:
        fail(org_id, job_id, error.code)
        return
    except SoftTimeLimitExceeded:
        fail(org_id, job_id, "took_too_long")
        return
    except RETRY_WHEN_UNAVAILABLE["autoretry_for"]:
        if self.request.called_directly or self.request.retries >= self.max_retries:
            fail(org_id, job_id, "internal_error")
        raise
    except Exception:
        fail(org_id, job_id, "internal_error")
        raise
    with worker_session(org_id) as db:
        job = db.get_one(ReportJob, job_id)
        job.status, job.finished_at = ReportStatus.READY, datetime.now(UTC)
        job.storage_key, job.size_bytes, job.row_count, job.scope = key, size, rows, scope
        service.tell(db, job)
    log.info("report_made", kind=job.kind, format=job.format, rows=rows, size_bytes=size)


async def _write(job: ReportJob, path: Path) -> tuple[int, str]:
    async with acting_for(job.user_id, job.organization_id, Permission.REPORTS_CREATE) as (
        db,
        tenant,
    ):
        kind, scope = ReportKind(job.kind), Filters.model_validate(job.filters).scope()
        service.assert_may(tenant, kind)
        seen = await service.scope_of(db, tenant)
        table = await make_table(db, tenant, kind, scope)
        subtitle = f"{tenant.organization.name}, {describe_days(scope.first_day, scope.last_day)}"
        return await WRITERS[job.format][0](table, path, subtitle), seen
