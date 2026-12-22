"""Deletion that organizations decide: old recorded data, former employees, and organizations.

The application's role cannot delete recorded data. The functions of the database that it calls here
check themselves whether the time has come.
"""

import uuid
from datetime import UTC, datetime

from sqlalchemy import delete, func, select

from app.audit.models import AuditLog
from app.billing.models import Subscription, SubscriptionStatus
from app.billing.service import PAID
from app.core.db import worker_session
from app.core.logging import get_logger
from app.core.storage import get_storage, is_configured
from app.employees.models import Employee
from app.organizations.models import Organization
from app.screenshots.models import Screenshot
from app.worker.celery_app import celery_app
from app.worker.maintenance import for_each_organization

log = get_logger(__name__)
BATCH = 10_000


@celery_app.task(name="maintenance.purge_recorded_data")
def purge_recorded_data() -> dict[str, int]:
    """Delete activity and attendance that is older than each organization wants to keep."""
    return {"deleted": for_each_organization("recorded_data", _purge_batch)}


def _purge_batch(org_id: uuid.UUID) -> int:
    with worker_session(org_id) as db:
        return db.scalar(select(func.purge_recorded_data(org_id, BATCH))) or 0


@celery_app.task(name="maintenance.erase")
def erase() -> dict[str, int]:
    """Delete the former employees and the organizations whose waiting time is over."""
    return {
        "employees": for_each_organization("employees", _erase_employee),
        "organizations": for_each_organization("organizations", _erase_organization),
    }


def _erase_employee(org_id: uuid.UUID) -> int:
    now = datetime.now(UTC)
    with worker_session(org_id) as db:
        employee_id = db.scalar(
            select(Employee.id)
            .where(Employee.organization_id == org_id, Employee.erase_at <= now)
            .with_for_update(skip_locked=True)
            .limit(1)
        )
        if employee_id is None:
            return 0
        if is_configured():
            # Files first: if the job stops in between, the next run finds the employee again.
            get_storage().delete_folder(f"{org_id}/screenshots/{employee_id}/")
        db.execute(delete(Screenshot).where(Screenshot.employee_id == employee_id))
        db.execute(select(func.erase_employee(org_id, employee_id)))
        db.add(
            AuditLog(
                organization_id=org_id,
                action="employee.erased",
                target_type="employee",
                target_id=str(employee_id),
            )
        )
    log.info("employee_erased", organization_id=str(org_id), employee_id=str(employee_id))
    return 1


def _erase_organization(org_id: uuid.UUID) -> int:
    now = datetime.now(UTC)
    with worker_session(org_id) as db:
        due = db.scalar(
            select(Organization.id).where(Organization.id == org_id, Organization.delete_at <= now)
        )
        if due is None:
            return 0
        if db.scalar(
            select(Subscription.id)
            .where(
                Subscription.organization_id == org_id,
                Subscription.external_id.is_not(None),
                (Subscription.status.in_(PAID) & Subscription.cancel_at_end.is_(False))
                | (Subscription.status == SubscriptionStatus.SCHEDULED),
            )
            .limit(1)
        ):
            # Nobody could cancel the payments afterwards.
            log.error("organization_kept", organization_id=str(org_id), reason="subscription")
            return 0
    if is_configured():
        for folder in (f"{org_id}/", f"organizations/{org_id}/"):
            get_storage().delete_folder(folder)
    # In steps, because millions of rows in one transaction would block the database for long.
    while True:
        with worker_session(org_id) as db:
            if not db.scalar(select(func.delete_organization(org_id, BATCH))):
                break
    log.info("organization_deleted", organization_id=str(org_id))
    return 0
