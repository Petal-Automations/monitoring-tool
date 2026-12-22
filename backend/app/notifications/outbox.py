"""Send waiting emails, and say so honestly when one could not be sent."""

import smtplib
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select

from app.auth.models import User
from app.core.config import get_settings
from app.core.db import worker_session
from app.core.logging import get_logger
from app.notifications import email
from app.notifications.kinds import KINDS
from app.notifications.models import Notification
from app.notifications.service import recipients
from app.organizations.models import Organization
from app.worker.celery_app import celery_app

log = get_logger(__name__)

MAX_ATTEMPTS = 8
MOST_PER_RUN = 200


@celery_app.task(name="notifications.send_waiting")
def send_waiting() -> dict[str, int]:
    sent = failed = 0
    with worker_session() as db:
        organizations = db.scalars(select(func.organizations_with_emails())).all()
    for org_id in organizations:
        while sent + failed < MOST_PER_RUN:
            result = _send_next(org_id)
            if result is None:
                break
            sent += result == "sent"
            failed += result in ("failed", "no_server")
            if result == "no_server":
                # The others would only wait for the same server.
                log.error("emails_wait_for_server")
                return {"sent": sent, "failed": failed}
    if sent or failed:
        log.info("emails_sent", sent=sent, failed=failed)
    return {"sent": sent, "failed": failed}


def _send_next(org_id: uuid.UUID) -> str | None:
    """Send one email. The row stays locked meanwhile, so that no other worker sends it too."""
    now = datetime.now(UTC)
    with worker_session(org_id) as db:
        row = db.scalar(
            select(Notification)
            .where(
                Notification.organization_id == org_id,
                Notification.email == "waiting",
                Notification.send_after <= now,
            )
            .order_by(Notification.send_after, Notification.id)
            .limit(1)
            .with_for_update(skip_locked=True)
        )
        if row is None:
            return None
        info = KINDS[row.kind]
        if row.user_id not in recipients(db, org_id, info.needs):
            # The person left, or their role no longer covers this.
            row.email = "none"
            return "skipped"
        user = db.get_one(User, row.user_id)
        organization = db.get_one(Organization, org_id)
        message = info.describe(row.params)
        base = get_settings().public_web_url.rstrip("/")
        # A header cannot hold a line break, and names come from customers.
        subject = " ".join(f"{message.title} ({organization.name})".split())
        text = (
            f"Hello {user.full_name},\n\n{message.text}\n\n{base}{message.path}\n\n"
            f"You receive this because of your role at {organization.name}. "
            f"Choose which emails you get: {base}/app/notifications"
        )
        try:
            email.deliver(user.email, subject, text)
        except OSError as error:  # includes every error of smtplib
            row.attempts += 1
            row.error = type(error).__name__
            if row.attempts >= MAX_ATTEMPTS:
                row.email = "failed"
            row.send_after = now + timedelta(minutes=2**row.attempts)
            log.warning("email_failed", notification_id=str(row.id), error=row.error)
            refused = isinstance(error, smtplib.SMTPRecipientsRefused | smtplib.SMTPDataError)
            return "failed" if refused else "no_server"
        row.email, row.sent_at, row.error = "sent", now, None
        return "sent"
