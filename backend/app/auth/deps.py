"""Request dependencies: database session, signed-in user and tenant context."""

import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Annotated

from fastapi import Depends, Header, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import Select, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from app.admin.models import PlatformAdmin, SupportAccess
from app.audit import service as audit
from app.auth.models import User, UserSession
from app.billing.api_usage import count_request
from app.core.db import get_db, set_rls_context
from app.core.errors import ApiError, forbidden, not_found, unauthorized
from app.core.security import decode_access_token
from app.organizations.models import (
    Organization,
    OrganizationMembership,
    OrganizationStatus,
    Role,
)
from app.organizations.permissions import OWNER_ROLE, SUPPORT_PERMISSIONS, Permission

DbSession = Annotated[AsyncSession, Depends(get_db, scope="function")]
_bearer = HTTPBearer(auto_error=False, description="Access token from /auth/login")


@dataclass(frozen=True)
class CurrentUser:
    user: User
    session_id: uuid.UUID
    second_factor: bool


async def get_current_user(
    db: DbSession,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> CurrentUser:
    return await authenticate(db, credentials.credentials if credentials else None)


async def authenticate(db: AsyncSession, token: str | None) -> CurrentUser:
    claims = decode_access_token(token) if token else None
    if claims is None:
        raise unauthorized()
    # The session is checked on every request, so revocation does not wait for token expiry.
    row = (
        await db.execute(
            select(User, UserSession.second_factor_at)
            .join(UserSession, UserSession.user_id == User.id)
            .where(
                User.id == claims.user_id,
                User.disabled_at.is_(None),
                UserSession.id == claims.session_id,
                UserSession.revoked_at.is_(None),
                UserSession.expires_at > datetime.now(UTC),
            )
        )
    ).one_or_none()
    if row is None:
        raise unauthorized("Your session has ended. Sign in again.")
    user, second_factor_at = row
    await set_rls_context(db, user_id=user.id)
    return CurrentUser(user, claims.session_id, second_factor_at is not None)


SignedIn = Annotated[CurrentUser, Depends(get_current_user)]


def require_second_factor(current: CurrentUser) -> None:
    """Staff of the platform can reach every organization, so a password alone is not enough."""
    if not current.second_factor:
        raise ApiError(
            403, "second_factor_required", "Turn on the second step for sign-in in your account."
        )


@dataclass(frozen=True)
class TenantContext:
    """An organization that the signed-in user is proven to belong to."""

    user: User
    organization: Organization
    role: Role

    @property
    def org_id(self) -> uuid.UUID:
        return self.organization.id

    @property
    def permissions(self) -> frozenset[Permission]:
        return self.role.effective_permissions

    @property
    def is_owner(self) -> bool:
        return self.role.key == OWNER_ROLE


async def resolve_tenant(db: AsyncSession, user: User, org_id: uuid.UUID) -> TenantContext:
    """Turn a client-supplied organization ID into a trusted context, or fail with 404.

    The membership lookup runs under the user's own row-level context. The organization context is
    set only after that lookup succeeds.
    """
    row = (
        await db.execute(
            select(OrganizationMembership, Organization)
            .join(Organization, Organization.id == OrganizationMembership.organization_id)
            .where(
                OrganizationMembership.organization_id == org_id,
                OrganizationMembership.user_id == user.id,
            )
            .options(joinedload(OrganizationMembership.role))
        )
    ).one_or_none()
    if row is None:
        # The same answer for "does not exist" and "not yours" reveals nothing about other tenants.
        raise not_found("The organization")
    membership, organization = row
    if organization.status != OrganizationStatus.ACTIVE:
        raise ApiError(403, "organization_suspended", "This organization is suspended.")
    await set_rls_context(db, org_id=org_id)
    count_request(org_id)
    return TenantContext(user, organization, membership.role)


def open_support(user_id: uuid.UUID) -> Select[SupportAccess]:
    """Support accesses that work now. Whoever is no longer staff loses them at once."""
    return (
        select(SupportAccess)
        .join(PlatformAdmin, PlatformAdmin.user_id == SupportAccess.requested_by)
        .where(
            SupportAccess.requested_by == user_id,
            SupportAccess.expires_at > datetime.now(UTC),
            SupportAccess.ended_at.is_(None),
        )
        .order_by(SupportAccess.expires_at.desc())
    )


def support_role(access: SupportAccess) -> Role:
    """Exists only in memory, so it can never be given to a member."""
    return Role(
        id=access.id,
        organization_id=access.organization_id,
        key="support",
        name="WorkPulse support",
        permissions=sorted(SUPPORT_PERMISSIONS),
    )


async def _member_or_support(
    request: Request, db: AsyncSession, current: CurrentUser, org_id: uuid.UUID
) -> TenantContext:
    """A member, or staff of the platform while the organization lets them look."""
    user = current.user
    try:
        return await resolve_tenant(db, user, org_id)
    except ApiError as refused:
        if refused.status != 404:
            raise
        access = await db.scalar(
            open_support(user.id).where(SupportAccess.organization_id == org_id).limit(1)
        )
        if access is None:
            raise
    require_second_factor(current)
    if request.method != "GET":
        raise forbidden("Support can only look.")
    await set_rls_context(db, org_id=org_id)
    organization = await db.get_one(Organization, org_id)
    if organization.status != OrganizationStatus.ACTIVE:
        raise ApiError(403, "organization_suspended", "This organization is suspended.")
    audit.record(
        db,
        request,
        "support.viewed",
        actor_id=user.id,
        org_id=org_id,
        target_type="support_access",
        target_id=access.id,
        details={"page": request.url.path},
    )
    return TenantContext(user, organization, support_role(access))


async def _tenant_from_header(
    request: Request,
    db: DbSession,
    current: SignedIn,
    organization_id: Annotated[uuid.UUID, Header(alias="X-Organization-ID")],
) -> TenantContext:
    return await _member_or_support(request, db, current, organization_id)


async def _tenant_from_path(
    request: Request, db: DbSession, current: SignedIn, organization_id: uuid.UUID
) -> TenantContext:
    return await _member_or_support(request, db, current, organization_id)


def _require(
    resolver: Callable[..., Awaitable[TenantContext]], permission: Permission
) -> Callable[..., Awaitable[TenantContext]]:
    async def check(
        tenant: Annotated[TenantContext, Depends(resolver)],
    ) -> TenantContext:
        if permission not in tenant.permissions:
            raise forbidden()
        return tenant

    return check


def tenant_with(permission: Permission) -> Callable[..., Awaitable[TenantContext]]:
    """Require a permission in the organization named by the X-Organization-ID header."""
    return _require(_tenant_from_header, permission)


def path_tenant_with(permission: Permission) -> Callable[..., Awaitable[TenantContext]]:
    """Require a permission in the organization named by the ``organization_id`` path parameter."""
    return _require(_tenant_from_path, permission)
