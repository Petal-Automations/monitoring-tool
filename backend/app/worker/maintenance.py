import uuid
from datetime import UTC, datetime, timedelta
from typing import Any, cast

from sqlalchemy import CursorResult, Result, delete, func, or_, select

from app.auth.models import UserSession, UserToken
from app.core.db import worker_session
from app.core.logging import get_logger
from app.core.storage import StorageError, get_storage, is_configured
from app.screenshots.models import Screenshot, ScreenshotStatus
from app.screenshots.service import KEEP_WAITING
from app.worker.celery_app import celery_app

log = get_logger(__name__)

KEEP_ENDED_SESSIONS = timedelta(days=30)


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
    if not is_configured():
        return {"deleted": 0}
    with worker_session() as db:
        organizations = db.scalars(select(func.organization_ids())).all()
    deleted = failed = 0
    for org_id in organizations:
        try:
            while count := _purge_batch(org_id):
                deleted += count
        except StorageError as error:
            # One organization must not keep the images of the others alive.
            failed += 1
            log.error(
                "screenshot_purge_failed", organization_id=str(org_id), error=type(error).__name__
            )
    log.info("screenshots_purged", deleted=deleted, failed_organizations=failed)
    if failed:
        raise RuntimeError(f"screenshots of {failed} organizations were not deleted")
    return {"deleted": deleted}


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
