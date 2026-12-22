import smtplib
from datetime import timedelta
from typing import Any

from sqlalchemy import select

from app.auth.models import TokenPurpose, User
from app.auth.service import create_user_token
from app.core.config import get_settings
from app.core.db import worker_session
from app.core.logging import get_logger
from app.notifications import email
from app.notifications.queue import ACCOUNT_EMAIL_TASK, AccountEmail
from app.worker.celery_app import celery_app

log = get_logger(__name__)


@celery_app.task(
    name=ACCOUNT_EMAIL_TASK,
    bind=True,
    autoretry_for=(OSError, smtplib.SMTPException),
    retry_backoff=5,
    retry_backoff_max=600,
    max_retries=6,
)
def send_account_email(self: Any, kind: AccountEmail, address: str) -> str:
    s = get_settings()
    base = s.public_web_url.rstrip("/")
    with worker_session() as db:
        user = db.scalar(select(User).where(User.email == address))
        if user is None or user.disabled_at is not None:
            return "skipped"
        if kind == "verify_email":
            if user.email_verified_at is not None:
                return "skipped"
            token = create_user_token(
                db,
                user.id,
                TokenPurpose.VERIFY_EMAIL,
                timedelta(hours=s.email_verification_hours),
            )
            subject = "Verify your email address"
            text = (
                f"Hello {user.full_name},\n\nVerify your email address to start using WorkPulse AI:"
                f"\n\n{base}/verify-email#token={token}\n\n"
                f"The link works once and expires in {s.email_verification_hours} hours."
            )
        elif kind == "reset_password":
            token = create_user_token(
                db,
                user.id,
                TokenPurpose.RESET_PASSWORD,
                timedelta(minutes=s.password_reset_minutes),
            )
            subject = "Reset your password"
            text = (
                f"Hello {user.full_name},\n\nChoose a new password for WorkPulse AI:"
                f"\n\n{base}/reset-password#token={token}\n\n"
                f"The link works once and expires in {s.password_reset_minutes} minutes. "
                "If you did not ask for this, you can ignore this email."
            )
        else:
            subject = "You already have an account"
            text = (
                f"Hello {user.full_name},\n\nSomeone tried to register with this address, which "
                f"already has a WorkPulse AI account.\n\nSign in: {base}/login\n"
                f"Forgot your password: {base}/forgot-password"
            )
    # The token is committed before the email leaves, so the link always works on arrival.
    email.deliver(address, subject, text)
    log.info("account_email_sent", kind=kind, attempt=self.request.retries + 1)
    return "sent"
