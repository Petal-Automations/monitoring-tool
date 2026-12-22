"""Tell people something in the application and by email."""

import uuid
from collections.abc import Collection
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.auth.models import User
from app.employees.models import Employee, EmployeeStatus
from app.notifications.kinds import KINDS, Kind
from app.notifications.models import Notification, NotificationSetting
from app.organizations.models import OrganizationMembership, Role
from app.organizations.permissions import Permission
from app.structure.models import TeamLead

KEEP = timedelta(days=90)


def recipients(
    db: Session, org_id: uuid.UUID, needs: Permission, about: Employee | None = None
) -> set[uuid.UUID]:
    """Members who may know something, and for one employee only those who can see that person."""
    rows = db.execute(
        select(OrganizationMembership.user_id, Role)
        .join(Role, Role.id == OrganizationMembership.role_id)
        .join(User, User.id == OrganizationMembership.user_id)
        .where(OrganizationMembership.organization_id == org_id, User.disabled_at.is_(None))
    )
    rights = {user_id: role.effective_permissions for user_id, role in rows}
    leads: set[uuid.UUID | None] = set()
    if about is not None and about.team_id is not None:
        leads = set(
            db.scalars(
                select(Employee.user_id)
                .join(TeamLead, TeamLead.employee_id == Employee.id)
                .where(
                    TeamLead.team_id == about.team_id,
                    Employee.organization_id == org_id,
                    Employee.status == EmployeeStatus.ACTIVE,
                )
            )
        )
    return {
        user_id
        for user_id, permissions in rights.items()
        if needs in permissions
        and (about is None or Permission.EMPLOYEES_READ_ALL in permissions or user_id in leads)
    }


def notify(
    db: Session,
    org_id: uuid.UUID,
    kind: Kind,
    params: dict[str, Any],
    *,
    key: str,
    about: Employee | None = None,
    only: Collection[uuid.UUID] | None = None,
) -> int:
    """Add the message in the caller's transaction. The same ``key`` reaches a person once."""
    info = KINDS[kind]
    people = recipients(db, org_id, info.needs, about)
    if only is not None:
        people &= set(only)
    if not people:
        return 0
    chosen = {
        row.user_id: row
        for row in db.scalars(
            select(NotificationSetting).where(
                NotificationSetting.organization_id == org_id,
                NotificationSetting.kind == kind,
                NotificationSetting.user_id.in_(people),
            )
        )
    }
    now, rows = datetime.now(UTC), []
    for user_id in sorted(people):
        ways = chosen.get(user_id, info)
        if ways.in_app or ways.email:
            rows.append(
                {
                    "id": uuid.uuid4(),
                    "organization_id": org_id,
                    "user_id": user_id,
                    "kind": kind,
                    "key": key,
                    "params": params,
                    "in_app": ways.in_app,
                    "email": "waiting" if ways.email else "none",
                    "attempts": 0,
                    "send_after": now if ways.email else None,
                    "created_at": now,
                }
            )
    if not rows:
        return 0
    added = db.scalars(
        insert(Notification)
        .values(rows)
        .on_conflict_do_nothing(index_elements=["organization_id", "user_id", "key"])
        .returning(Notification.id)
    )
    return len(added.all())
