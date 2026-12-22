"""Hand email jobs to the worker."""

import uuid
from typing import Literal

from kombu.exceptions import OperationalError
from starlette.concurrency import run_in_threadpool

from app.core.errors import ApiError
from app.core.logging import get_logger
from app.worker.celery_app import celery_app

log = get_logger(__name__)

AccountEmail = Literal[
    "verify_email",
    "already_registered",
    "reset_password",
    "password_changed",
    "session_reused",
    "second_factor_on",
    "second_factor_off",
    "recovery_code_used",
    "organization_deletion",
]
ACCOUNT_EMAIL_TASK = "notifications.account_email"
INVITATION_TASK = "notifications.invitation"


async def _enqueue(task: str, *args: str) -> None:
    try:
        await run_in_threadpool(celery_app.send_task, task, args=list(args), retry=False)
    except OperationalError as exc:
        log.error("email_enqueue_failed", task=task, exc_info=exc)
        raise ApiError(
            503, "email_unavailable", "We could not send the email. Please try again shortly."
        ) from exc


async def enqueue_account_email(kind: AccountEmail, email: str) -> None:
    """Queue an account email. The job holds no token: the worker creates it when it sends."""
    await _enqueue(ACCOUNT_EMAIL_TASK, kind, email)


async def enqueue_security_email(kind: AccountEmail, email: str) -> None:
    """Tell a person about their own account after the fact, which must not fail because of it."""
    try:
        await enqueue_account_email(kind, email)
    except ApiError:
        log.error("security_email_lost", kind=kind)


async def enqueue_invitation(org_id: uuid.UUID, invitation_id: uuid.UUID) -> None:
    await _enqueue(INVITATION_TASK, str(org_id), str(invitation_id))
