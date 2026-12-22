from datetime import UTC, datetime, timedelta
from typing import Any, cast

from sqlalchemy import CursorResult, Result, delete, or_

from app.auth.models import UserSession, UserToken
from app.core.db import worker_session
from app.core.logging import get_logger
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
