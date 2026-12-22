import smtplib
import uuid
from datetime import timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import OperationalError

from app.auth.models import TokenPurpose, User
from app.auth.service import create_user_token
from app.core.config import get_settings
from app.core.db import worker_session
from app.core.logging import get_logger
from app.core.security import new_tenant_token
from app.employees.models import Employee, EmployeeInvitation
from app.notifications import email
from app.notifications.queue import ACCOUNT_EMAIL_TASK, INVITATION_TASK, AccountEmail
from app.organizations.models import Organization
from app.worker.celery_app import celery_app

log = get_logger(__name__)


_RETRY: dict[str, Any] = {
    "autoretry_for": (OSError, smtplib.SMTPException, OperationalError),
    "retry_backoff": 5,
    "retry_backoff_max": 600,
    "max_retries": 6,
}


@celery_app.task(name=ACCOUNT_EMAIL_TASK, bind=True, **_RETRY)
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
        elif kind == "password_changed":
            subject = "Your password was changed"
            text = (
                f"Hello {user.full_name},\n\nThe password of your WorkPulse AI account was changed "
                "just now, and your other devices were signed out.\n\nIf this was not you, choose "
                f"a new password at once: {base}/forgot-password"
            )
        elif kind == "second_factor_on":
            subject = "Sign-in now needs a second step"
            text = (
                f"Hello {user.full_name},\n\nFrom now on, signing in to WorkPulse AI needs your "
                "password and a code from your app. Your other devices were signed out. Keep your "
                "recovery codes in a safe place.\n\nIf this was not you, contact your "
                "administrator at once."
            )
        elif kind == "second_factor_off":
            subject = "The second step of signing in was turned off"
            text = (
                f"Hello {user.full_name},\n\nYour password alone signs in to WorkPulse AI "
                "again.\n\n"
                f"If this was not you, choose a new password at once: {base}/forgot-password"
            )
        elif kind == "recovery_code_used":
            subject = "A recovery code was used"
            text = (
                f"Hello {user.full_name},\n\nSomeone used one of your recovery codes and your "
                "password for WorkPulse AI just now. Each code works once.\n\n"
                f"If this was not you, choose a new password at once: {base}/forgot-password"
            )
        elif kind == "organization_deletion":
            subject = "One of your organizations will be deleted"
            text = (
                f"Hello {user.full_name},\n\nAn owner decided to delete an organization that you "
                "own in WorkPulse AI, with everything in it. This happens in 14 days.\n\nUntil "
                f"then, each owner can stop it on the page of the organization: {base}/app/settings"
            )
        elif kind == "session_reused":
            subject = "We ended a session of your account"
            text = (
                f"Hello {user.full_name},\n\nAn old key of one of your WorkPulse AI sessions was "
                "used again. That can mean that someone copied it, so we ended that session.\n\n"
                "If you notice something that you did not do, choose a new password: "
                f"{base}/forgot-password"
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


@celery_app.task(name=INVITATION_TASK, bind=True, **_RETRY)
def send_invitation(self: Any, org_id: str, invitation_id: str) -> str:
    base = get_settings().public_web_url.rstrip("/")
    with worker_session(uuid.UUID(org_id)) as db:
        row = db.execute(
            select(EmployeeInvitation, Employee, Organization)
            .join(Employee, Employee.id == EmployeeInvitation.employee_id)
            .join(Organization, Organization.id == EmployeeInvitation.organization_id)
            .where(
                EmployeeInvitation.id == uuid.UUID(invitation_id),
                EmployeeInvitation.accepted_at.is_(None),
                EmployeeInvitation.revoked_at.is_(None),
            )
        ).one_or_none()
        if row is None:
            return "skipped"
        invitation, employee, organization = row
        token, invitation.token_hash = new_tenant_token(organization.id)
        address = invitation.email
        # A header cannot hold a line break, and the name comes from a customer.
        subject = " ".join(f"Join {organization.name} on WorkPulse AI".split())
        text = (
            f"Hello {employee.full_name},\n\n{organization.name} uses WorkPulse AI for "
            "attendance and working time, and invites you to your own account. There you can see "
            "your schedule and whether monitoring is on."
            f"\n\n{base}/accept-invite#token={token}\n\n"
            "The link works once and expires in 7 days."
        )
    email.deliver(address, subject, text)
    log.info("invitation_sent", organization_id=org_id, attempt=self.request.retries + 1)
    return "sent"
