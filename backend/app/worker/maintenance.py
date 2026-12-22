import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any, cast

from sqlalchemy import CursorResult, Result, delete, func, or_, select, update

from app.ai.models import AiInsight, InsightStatus
from app.auth.models import UserSession, UserToken
from app.core.db import worker_session
from app.core.logging import get_logger
from app.core.storage import StorageError, get_storage, is_configured
from app.notifications.models import Notification
from app.notifications.service import KEEP as KEEP_NOTIFICATIONS
from app.reports.models import ReportJob, ReportStatus
from app.reports.service import key_for
from app.screenshots.models import Screenshot, ScreenshotStatus
from app.screenshots.service import KEEP_WAITING
from app.worker.celery_app import celery_app

log = get_logger(__name__)

KEEP_ENDED_SESSIONS = timedelta(days=30)
GIVE_UP = timedelta(hours=2)


def _deleted(result: Result[Any]) -> int:
    return cast(CursorResult[Any], result).rowcount


@celery_app.task(name="maintenance.purge_expired_credentials")
def purge_expired_credentials() -> dict[str, int]:
    """Delete spent tokens and sessions that ended a while ago. Refresh tokens cascade."""
    now = datetime.now(UTC)
    with worker_session() as db:
        tokens = _deleted(db.execute(delete(UserToken).where(UserToken.expires_at < now)))
        cutoff = now - KEEP_ENDED_SESSIONS
        sessions = _deleted(
            db.execute(
                delete(UserSession).where(
                    or_(UserSession.expires_at < cutoff, UserSession.revoked_at < cutoff)
                )
            )
        )
    result = {"user_records": tokens, "sessions": sessions}
    log.info("expired_credentials_purged", **result)
    return result


@celery_app.task(name="maintenance.purge_screenshots")
def purge_screenshots() -> dict[str, int]:
    """Delete images whose time is over, and uploads that were never confirmed.

    The object goes first, its row second. If the job stops in between, the next run finds the row
    again, so no image is ever left behind without a record of it.
    """
    return {
        "deleted": _for_each_organization("screenshots", _purge_batch) if is_configured() else 0
    }


@celery_app.task(name="maintenance.purge_reports")
def purge_reports() -> dict[str, int]:
    """Delete report files after their time, and give up on reports that never finished."""
    return {
        "deleted": _for_each_organization("reports", _purge_report_batch) if is_configured() else 0
    }


@celery_app.task(name="maintenance.purge_insights")
def purge_insights() -> dict[str, int]:
    """Delete AI summaries after their time, and give up on those that never finished."""
    return {"deleted": _for_each_organization("insights", _purge_insight_batch)}


@celery_app.task(name="maintenance.purge_notifications")
def purge_notifications() -> dict[str, int]:
    return {"deleted": _for_each_organization("notifications", _purge_notification_batch)}


def _purge_notification_batch(org_id: uuid.UUID) -> int:
    with worker_session(org_id) as db:
        db.execute(
            delete(Notification).where(
                Notification.organization_id == org_id,
                Notification.created_at < datetime.now(UTC) - KEEP_NOTIFICATIONS,
            )
        )
    return 0


def _for_each_organization(what: str, purge: Callable[[uuid.UUID], int]) -> int:
    with worker_session() as db:
        organizations = db.scalars(select(func.organization_ids())).all()
    deleted = failed = 0
    for org_id in organizations:
        try:
            while count := purge(org_id):
                deleted += count
        except StorageError as error:
            # One organization must not keep the files of the others alive.
            failed += 1
            log.error(
                "purge_failed", what=what, organization_id=str(org_id), error=type(error).__name__
            )
    log.info("purged", what=what, deleted=deleted, failed_organizations=failed)
    if failed:
        raise RuntimeError(f"{what} of {failed} organizations were not deleted")
    return deleted


def _purge_insight_batch(org_id: uuid.UUID) -> int:
    now = datetime.now(UTC)
    with worker_session(org_id) as db:
        db.execute(
            update(AiInsight)
            .where(
                AiInsight.organization_id == org_id,
                AiInsight.status.in_([InsightStatus.WAITING, InsightStatus.RUNNING]),
                AiInsight.created_at < now - GIVE_UP,
            )
            .values(status=InsightStatus.FAILED, error="took_too_long", finished_at=now)
        )
        db.execute(
            delete(AiInsight).where(
                AiInsight.organization_id == org_id, AiInsight.expires_at <= now
            )
        )
    # One statement deletes all of them, so there is no second batch.
    return 0


def _purge_report_batch(org_id: uuid.UUID) -> int:
    now = datetime.now(UTC)
    with worker_session(org_id) as db:
        db.execute(
            update(ReportJob)
            .where(
                ReportJob.organization_id == org_id,
                ReportJob.status.in_([ReportStatus.WAITING, ReportStatus.RUNNING]),
                ReportJob.created_at < now - GIVE_UP,
            )
            .values(status=ReportStatus.FAILED, error="took_too_long", finished_at=now)
        )
        expired = db.scalars(
            select(ReportJob)
            .where(ReportJob.organization_id == org_id, ReportJob.expires_at <= now)
            .limit(500)
            .with_for_update(skip_locked=True)
        ).all()
        if expired:
            # By name and not by what the row says, in case a worker crashed after the upload.
            get_storage().delete([key_for(job) for job in expired])
            db.execute(delete(ReportJob).where(ReportJob.id.in_([job.id for job in expired])))
    return len(expired)


def _purge_batch(org_id: uuid.UUID) -> int:
    now = datetime.now(UTC)
    with worker_session(org_id) as db:
        expired = db.execute(
            select(Screenshot.id, Screenshot.storage_key)
            .where(
                Screenshot.organization_id == org_id,
                or_(
                    Screenshot.expires_at <= now,
                    (Screenshot.status == ScreenshotStatus.WAITING)
                    & (Screenshot.created_at < now - KEEP_WAITING),
                ),
            )
            .limit(500)
            .with_for_update(skip_locked=True)
        ).all()
        if expired:
            get_storage().delete([key for _, key in expired])
            db.execute(delete(Screenshot).where(Screenshot.id.in_([i for i, _ in expired])))
    return len(expired)
