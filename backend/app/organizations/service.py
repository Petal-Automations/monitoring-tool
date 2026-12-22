import re
import secrets
import unicodedata
import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.analytics.defaults import standard_categories
from app.auth.deps import TenantContext
from app.auth.models import User
from app.billing.service import start_trial
from app.core.db import set_rls_context
from app.core.errors import ApiError, forbidden, not_found
from app.monitoring.defaults import standard_policy
from app.organizations.models import (
    Organization,
    OrganizationMembership,
    OrganizationSettings,
    Role,
)
from app.organizations.permissions import DEFAULT_ROLES, OWNER_ROLE, Permission
from app.structure.service import standard_week

# Enough to compare a year. Each organization can choose another time, or none.
ACTIVITY_KEEP_DAYS = 365


def slugify(name: str) -> str:
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    base = re.sub(r"[^a-z0-9]+", "-", ascii_name.lower()).strip("-")[:60] or "org"
    return f"{base}-{secrets.token_hex(3)}"


async def create_organization(
    db: AsyncSession, owner: User, name: str, timezone: str = "UTC"
) -> Organization:
    org_id = uuid.uuid4()
    await set_rls_context(db, user_id=owner.id, org_id=org_id)
    organization = Organization(id=org_id, name=name, slug=slugify(name))
    db.add(organization)
    await db.flush()
    roles = [
        Role(
            id=uuid.uuid4(),
            organization_id=org_id,
            key=t.key,
            name=t.name,
            is_system=True,
            permissions=sorted(t.permissions),
        )
        for t in DEFAULT_ROLES
    ]
    db.add_all(
        [
            OrganizationSettings(
                organization_id=org_id, timezone=timezone, activity_keep_days=ACTIVITY_KEEP_DAYS
            ),
            standard_week(org_id),
            standard_policy(org_id),
            *standard_categories(org_id),
            *roles,
        ]
    )
    await db.flush()
    await start_trial(db, org_id)
    owner_role = next(r for r in roles if r.key == OWNER_ROLE)
    db.add(OrganizationMembership(organization_id=org_id, user_id=owner.id, role_id=owner_role.id))
    await db.flush()
    return organization


def assert_can_grant(tenant: TenantContext, permissions: frozenset[Permission]) -> None:
    """Nobody can hand out, or take over, access that they do not hold themselves."""
    if not permissions <= tenant.permissions:
        raise forbidden("You cannot manage a role with permissions that you do not have.")


async def get_role(db: AsyncSession, tenant: TenantContext, role_id: uuid.UUID) -> Role:
    role = await db.scalar(
        select(Role)
        .where(Role.id == role_id, Role.organization_id == tenant.org_id)
        .with_for_update()
    )
    if role is None:
        raise not_found("The role")
    return role


async def get_membership(
    db: AsyncSession, tenant: TenantContext, membership_id: uuid.UUID
) -> tuple[OrganizationMembership, Role]:
    # Lock the organization first: two owners demoting each other at once would leave no owner.
    await db.execute(
        select(Organization.id).where(Organization.id == tenant.org_id).with_for_update()
    )
    row = (
        await db.execute(
            select(OrganizationMembership, Role)
            .join(Role, Role.id == OrganizationMembership.role_id)
            .where(
                OrganizationMembership.id == membership_id,
                OrganizationMembership.organization_id == tenant.org_id,
            )
        )
    ).one_or_none()
    if row is None:
        raise not_found("The member")
    return row[0], row[1]


async def assert_can_change_member(
    db: AsyncSession, tenant: TenantContext, current_role: Role
) -> None:
    assert_can_grant(tenant, current_role.effective_permissions)
    if current_role.key != OWNER_ROLE:
        return
    if not tenant.is_owner:
        raise forbidden("Only an owner can change another owner.")
    owners = await db.scalar(
        select(func.count())
        .select_from(OrganizationMembership)
        .where(
            OrganizationMembership.organization_id == tenant.org_id,
            OrganizationMembership.role_id == current_role.id,
        )
    )
    if (owners or 0) <= 1:
        raise ApiError(409, "last_owner", "An organization must keep at least one owner.")
