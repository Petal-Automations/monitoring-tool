"""Hand email jobs to the worker."""

from typing import Literal

from kombu.exceptions import OperationalError
from starlette.concurrency import run_in_threadpool

from app.core.errors import ApiError
from app.core.logging import get_logger
from app.worker.celery_app import celery_app

log = get_logger(__name__)

AccountEmail = Literal["verify_email", "already_registered", "reset_password"]
ACCOUNT_EMAIL_TASK = "notifications.account_email"


async def enqueue_account_email(kind: AccountEmail, email: str) -> None:
    """Queue an account email. The job holds no token: the worker creates it when it sends."""
    try:
        await run_in_threadpool(
            celery_app.send_task, ACCOUNT_EMAIL_TASK, args=[kind, email], retry=False
        )
    except OperationalError as exc:
        log.error("email_enqueue_failed", kind=kind, exc_info=exc)
        raise ApiError(
            503, "email_unavailable", "We could not send the email. Please try again shortly."
        ) from exc
