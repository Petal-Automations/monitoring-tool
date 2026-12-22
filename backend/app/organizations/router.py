import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy import func, or_, select, update

from app.audit import service as audit
from app.auth.deps import DbSession, SignedIn, TenantContext, path_tenant_with, tenant_with
from app.auth.models import User
from app.core.errors import ApiError, forbidden
from app.core.pagination import Page, Pagination
from app.employees.models import Employee
from app.organizations import service
from app.organizations.models import (
    Organization,
    OrganizationMembership,
    OrganizationSettings,
    Role,
)
from app.organizations.permissions import (
    DEFAULT_ROLES,
    OWNER_ROLE,
    PERMISSION_DESCRIPTIONS,
    Permission,
)
from app.organizations.schemas import (
    MemberOut,
    MemberPatch,
    OrganizationCreate,
    OrganizationOut,
    OrganizationPatch,
    PermissionOut,
    RoleCreate,
    RoleOut,
    RolePatch,
    SettingsOut,
    SettingsPatch,
)

MAX_ORGANIZATIONS_PER_USER = 10

organizations = APIRouter(prefix="/organizations", tags=["organizations"])
members = APIRouter(prefix="/members", tags=["members"])
roles = APIRouter(prefix="/roles", tags=["roles"])

CanReadOrg = Annotated[TenantContext, Depends(path_tenant_with(Permission.ORGANIZATION_READ))]
CanUpdateOrg = Annotated[TenantContext, Depends(path_tenant_with(Permission.ORGANIZATION_UPDATE))]
CanReadMembers = Annotated[TenantContext, Depends(tenant_with(Permission.MEMBERS_READ))]
CanManageMembers = Annotated[TenantContext, Depends(tenant_with(Permission.MEMBERS_MANAGE))]
CanReadRoles = Annotated[TenantContext, Depends(tenant_with(Permission.ROLES_READ))]
CanManageRoles = Annotated[TenantContext, Depends(tenant_with(Permission.ROLES_MANAGE))]


# Organizations


@organizations.get("")
async def list_my_organizations(
    db: DbSession, current: SignedIn, page: Pagination
) -> Page[OrganizationOut]:
    mine = (
        select(Organization)
        .join(OrganizationMembership, OrganizationMembership.organization_id == Organization.id)
        .where(OrganizationMembership.user_id == current.user.id)
    )
    total = await db.scalar(select(func.count()).select_from(mine.subquery()))
    rows = await db.scalars(
        mine.order_by(Organization.name, Organization.id).offset(page.offset).limit(page.page_size)
    )
    return Page(
        items=[OrganizationOut.model_validate(o) for o in rows],
        total=total or 0,
        page=page.page,
        page_size=page.page_size,
    )


@organizations.post("", status_code=201)
async def create_organization(
    body: OrganizationCreate, request: Request, db: DbSession, current: SignedIn
) -> OrganizationOut:
    # Lock the user row, so that parallel requests cannot pass the limit together.
    await db.execute(select(User.id).where(User.id == current.user.id).with_for_update())
    count = await db.scalar(
        select(func.count())
        .select_from(OrganizationMembership)
        .where(OrganizationMembership.user_id == current.user.id)
    )
    if (count or 0) >= MAX_ORGANIZATIONS_PER_USER:
        raise ApiError(409, "organization_limit", "You have reached the organization limit.")
    organization = await service.create_organization(db, current.user, body.name, body.timezone)
    audit.record(
        db,
        request,
        "organization.created",
        actor_id=current.user.id,
        org_id=organization.id,
        target_type="organization",
        target_id=organization.id,
    )
    return OrganizationOut.model_validate(organization)


@organizations.get("/{organization_id}")
async def get_organization(tenant: CanReadOrg) -> OrganizationOut:
    return OrganizationOut.model_validate(tenant.organization)


@organizations.patch("/{organization_id}")
async def update_organization(
    body: OrganizationPatch, request: Request, db: DbSession, tenant: CanUpdateOrg
) -> OrganizationOut:
    before = tenant.organization.name
    tenant.organization.name = body.name
    audit.record(
        db,
        request,
        "organization.updated",
        actor_id=tenant.user.id,
        org_id=tenant.org_id,
        target_type="organization",
        target_id=tenant.org_id,
        details={"name": {"from": before, "to": body.name}},
    )
    await db.flush()
    return OrganizationOut.model_validate(tenant.organization)


@organizations.get("/{organization_id}/settings")
async def get_organization_settings(db: DbSession, tenant: CanReadOrg) -> SettingsOut:
    settings = await db.get_one(OrganizationSettings, tenant.org_id)
    return SettingsOut.model_validate(settings)


@organizations.patch("/{organization_id}/settings")
async def update_organization_settings(
    body: SettingsPatch, request: Request, db: DbSession, tenant: CanUpdateOrg
) -> SettingsOut:
    settings = await db.get_one(OrganizationSettings, tenant.org_id, with_for_update=True)
    changes: dict[str, object] = {}
    for field, value in body.model_dump(exclude_unset=True).items():
        if value is None and field != "privacy_contact_email":
            raise ApiError(422, "validation_error", f"{field} cannot be empty.")
        before = getattr(settings, field)
        if before != value:
            changes[field] = {"from": before, "to": value}
            setattr(settings, field, value)
    if changes:
        audit.record(
            db,
            request,
            "organization.settings_updated",
            actor_id=tenant.user.id,
            org_id=tenant.org_id,
            target_type="organization",
            target_id=tenant.org_id,
            details=changes,
        )
        await db.flush()
        await db.refresh(settings)
    return SettingsOut.model_validate(settings)


# Members


def _member_out(membership: OrganizationMembership, user: User, role: Role) -> MemberOut:
    return MemberOut(
        id=membership.id,
        user_id=user.id,
        full_name=user.full_name,
        email=user.email,
        role_id=role.id,
        role_name=role.name,
        is_owner=role.key == OWNER_ROLE,
        joined_at=membership.created_at,
    )


@members.get("")
async def list_members(
    db: DbSession,
    tenant: CanReadMembers,
    page: Pagination,
    search: Annotated[str | None, Query(max_length=100)] = None,
    role_id: uuid.UUID | None = None,
) -> Page[MemberOut]:
    query = (
        select(OrganizationMembership, User, Role)
        .join(User, User.id == OrganizationMembership.user_id)
        .join(Role, Role.id == OrganizationMembership.role_id)
        .where(OrganizationMembership.organization_id == tenant.org_id)
    )
    if search:
        query = query.where(
            or_(
                User.full_name.icontains(search, autoescape=True),
                User.email.icontains(search, autoescape=True),
            )
        )
    if role_id:
        query = query.where(OrganizationMembership.role_id == role_id)
    total = await db.scalar(
        query.with_only_columns(func.count(), maintain_column_froms=True).order_by(None)
    )
    rows = await db.execute(
        query.order_by(User.full_name, OrganizationMembership.id)
        .offset(page.offset)
        .limit(page.page_size)
    )
    return Page(
        items=[_member_out(m, u, r) for m, u, r in rows],
        total=total or 0,
        page=page.page,
        page_size=page.page_size,
    )


@members.patch("/{membership_id}")
async def change_member_role(
    membership_id: uuid.UUID,
    body: MemberPatch,
    request: Request,
    db: DbSession,
    tenant: CanManageMembers,
) -> MemberOut:
    membership, current_role = await service.get_membership(db, tenant, membership_id)
    new_role = await service.get_role(db, tenant, body.role_id)
    if new_role.id != current_role.id:
        await service.assert_can_change_member(db, tenant, current_role)
        service.assert_can_grant(tenant, new_role.effective_permissions)
        if new_role.key == OWNER_ROLE and not tenant.is_owner:
            raise forbidden("Only an owner can make someone an owner.")
        membership.role_id = new_role.id
        audit.record(
            db,
            request,
            "member.role_changed",
            actor_id=tenant.user.id,
            org_id=tenant.org_id,
            target_type="membership",
            target_id=membership.id,
            details={"role": {"from": current_role.key, "to": new_role.key}},
        )
        await db.flush()
    user = await db.get_one(User, membership.user_id)
    return _member_out(membership, user, new_role)


@members.delete("/{membership_id}", status_code=204)
async def remove_member(
    membership_id: uuid.UUID, request: Request, db: DbSession, tenant: CanManageMembers
) -> Response:
    membership, role = await service.get_membership(db, tenant, membership_id)
    await service.assert_can_change_member(db, tenant, role)
    await db.delete(membership)
    # The employee record stays, without a sign-in, so that the person can be invited again.
    await db.execute(
        update(Employee)
        .where(Employee.organization_id == tenant.org_id, Employee.user_id == membership.user_id)
        .values(user_id=None)
    )
    audit.record(
        db,
        request,
        "member.removed",
        actor_id=tenant.user.id,
        org_id=tenant.org_id,
        target_type="user",
        target_id=membership.user_id,
        details={"role": role.key},
    )
    return Response(status_code=204)


# Roles


async def _role_out(db: DbSession, role: Role) -> RoleOut:
    count = await db.scalar(
        select(func.count())
        .select_from(OrganizationMembership)
        .where(
            OrganizationMembership.organization_id == role.organization_id,
            OrganizationMembership.role_id == role.id,
        )
    )
    return RoleOut(
        id=role.id,
        key=role.key,
        name=role.name,
        is_system=role.is_system,
        permissions=sorted(role.effective_permissions),
        member_count=count or 0,
    )


@roles.get("/permissions")
async def list_permissions(_: CanReadRoles) -> list[PermissionOut]:
    return [PermissionOut(key=p, description=d) for p, d in PERMISSION_DESCRIPTIONS.items()]


@roles.get("")
async def list_roles(db: DbSession, tenant: CanReadRoles) -> list[RoleOut]:
    rows = await db.scalars(
        select(Role).where(Role.organization_id == tenant.org_id).order_by(Role.name, Role.id)
    )
    # Built-in roles come first, from most to least access.
    rank = {template.key: i for i, template in enumerate(DEFAULT_ROLES)}
    ordered = sorted(rows, key=lambda role: rank.get(role.key, len(rank)))
    return [await _role_out(db, role) for role in ordered]


@roles.post("", status_code=201)
async def create_role(
    body: RoleCreate, request: Request, db: DbSession, tenant: CanManageRoles
) -> RoleOut:
    service.assert_can_grant(tenant, frozenset(body.permissions))
    role = Role(
        organization_id=tenant.org_id,
        key=f"custom_{uuid.uuid4().hex[:12]}",
        name=body.name,
        is_system=False,
        permissions=sorted(body.permissions),
    )
    db.add(role)
    await db.flush()
    audit.record(
        db,
        request,
        "role.created",
        actor_id=tenant.user.id,
        org_id=tenant.org_id,
        target_type="role",
        target_id=role.id,
        details={"name": role.name, "permissions": role.permissions},
    )
    return await _role_out(db, role)


@roles.patch("/{role_id}")
async def update_role(
    role_id: uuid.UUID, body: RolePatch, request: Request, db: DbSession, tenant: CanManageRoles
) -> RoleOut:
    role = await service.get_role(db, tenant, role_id)
    if role.key == OWNER_ROLE:
        raise forbidden("The owner role always has every permission and cannot be changed.")
    service.assert_can_grant(tenant, role.effective_permissions)
    changes: dict[str, object] = {}
    if body.name is not None and body.name != role.name:
        changes["name"] = {"from": role.name, "to": body.name}
        role.name = body.name
    if body.permissions is not None and body.permissions != role.effective_permissions:
        service.assert_can_grant(tenant, frozenset(body.permissions))
        after = sorted(body.permissions)
        changes["permissions"] = {"from": sorted(role.effective_permissions), "to": after}
        role.permissions = [str(p) for p in after]
    if changes:
        audit.record(
            db,
            request,
            "role.updated",
            actor_id=tenant.user.id,
            org_id=tenant.org_id,
            target_type="role",
            target_id=role.id,
            details=changes,
        )
        await db.flush()
    return await _role_out(db, role)


@roles.delete("/{role_id}", status_code=204)
async def delete_role(
    role_id: uuid.UUID, request: Request, db: DbSession, tenant: CanManageRoles
) -> Response:
    role = await service.get_role(db, tenant, role_id)
    if role.is_system:
        raise ApiError(409, "system_role", "Built-in roles cannot be deleted.")
    service.assert_can_grant(tenant, role.effective_permissions)
    if (await _role_out(db, role)).member_count:
        raise ApiError(409, "role_in_use", "Move this role's members to another role first.")
    await db.delete(role)
    audit.record(
        db,
        request,
        "role.deleted",
        actor_id=tenant.user.id,
        org_id=tenant.org_id,
        target_type="role",
        target_id=role.id,
        details={"name": role.name},
    )
    return Response(status_code=204)
