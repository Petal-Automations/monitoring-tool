"""The area of the platform's own staff. No role inside an organization can open it."""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Query, Request
from pydantic import AwareDatetime
from sqlalchemy import func, or_, select, text
from sqlalchemy.exc import IntegrityError

from app.admin import service
from app.admin.deps import Staff, record
from app.admin.models import AdminAction, PlatformAdmin, SupportAccess
from app.admin.schemas import (
    ActionOut,
    AdminOrganization,
    AdminOrganizationDetail,
    AdminPlan,
    AdminPrice,
    AdminUser,
    Contact,
    GrantIn,
    Health,
    Overview,
    PlanIn,
    PlanPatch,
    PriceIn,
    ReasonIn,
    StatusIn,
    SubscriptionRow,
    SupportIn,
    SupportOut,
    UsageDay,
    UserIn,
)
from app.auth.deps import DbSession
from app.auth.models import User
from app.auth.service import revoke_sessions
from app.billing import service as billing
from app.billing.models import Feature, Invoice, PlanPrice, SubscriptionPlan, UsageRecord
from app.billing.schemas import InvoiceOut
from app.core.db import set_rls_context
from app.core.errors import ApiError, not_found
from app.core.pagination import Page, Pagination
from app.notifications.service import notify
from app.organizations.models import Organization, OrganizationMembership, Role
from app.organizations.permissions import OWNER_ROLE

router = APIRouter(prefix="/admin", tags=["platform"])

ANSWER_WITHIN = timedelta(days=7)
Search = Annotated[str | None, Query(max_length=120)]


@router.get("/overview")
async def get_overview(db: DbSession, staff: Staff) -> Overview:
    return await service.overview(db)


@router.get("/system-health")
async def get_system_health(db: DbSession, staff: Staff) -> Health:
    return await service.health(db)


# Organizations


async def _organizations(
    db: DbSession, search: str | None, status: str | None, limit: int, offset: int
) -> tuple[list[AdminOrganization], int]:
    rows = (
        await db.execute(
            text("SELECT * FROM admin_organizations(:search, :status, NULL, :limit, :offset)"),
            {"search": search, "status": status, "limit": limit, "offset": offset},
        )
    ).all()
    ids = [row.id for row in rows]
    states = await service.plan_states(db, await service.subscriptions_of(db, ids), ids)
    fields = AdminOrganization.model_fields.keys() - {"plan"}
    return [
        AdminOrganization(**{f: getattr(row, f) for f in fields}, plan=states[row.id])
        for row in rows
    ], rows[0].total if rows else 0


@router.get("/organizations")
async def list_organizations(
    db: DbSession,
    staff: Staff,
    page: Pagination,
    search: Search = None,
    status: Literal["active", "suspended"] | None = None,
) -> Page[AdminOrganization]:
    """Numbers about each organization, newest first. No names of employees and no activity."""
    items, total = await _organizations(db, search, status, page.page_size, page.offset)
    return Page(items=items, total=total, page=page.page, page_size=page.page_size)


async def _enter(db: DbSession, org_id: uuid.UUID, *, lock: bool = False) -> Organization:
    """Set the database context to one organization, for its own metadata only."""
    await set_rls_context(db, org_id=org_id)
    organization = await db.get(Organization, org_id, with_for_update=lock or None)
    if organization is None:
        raise not_found("The organization")
    return organization


@router.get("/organizations/{id}")
async def get_organization(id: uuid.UUID, db: DbSession, staff: Staff) -> AdminOrganizationDetail:
    organization = await _enter(db, id)
    owners = await db.execute(
        select(User.full_name, User.email)
        .join(OrganizationMembership, OrganizationMembership.user_id == User.id)
        .join(Role, Role.id == OrganizationMembership.role_id)
        .where(OrganizationMembership.organization_id == id, Role.key == OWNER_ROLE)
        .order_by(User.full_name)
    )
    usage = await db.scalars(
        select(UsageRecord)
        .where(
            UsageRecord.organization_id == id,
            UsageRecord.day > datetime.now(UTC).date() - timedelta(days=31),
        )
        .order_by(UsageRecord.day)
    )
    invoices = await db.scalars(
        select(Invoice)
        .where(Invoice.organization_id == id)
        .order_by(Invoice.issued_at.desc())
        .limit(24)
    )
    plans = {p.id: p.name for p in await db.scalars(select(SubscriptionPlan))}
    rows = await service.subscriptions_of(db, [id])
    totals = (
        await db.execute(
            text("SELECT * FROM admin_organizations(NULL, NULL, :id, 1, 0)"),
            {"id": id},
        )
    ).one()
    states = await service.plan_states(db, rows, [id])
    return AdminOrganizationDetail(
        id=id,
        name=organization.name,
        status=totals.status,
        created_at=organization.created_at,
        members=totals.members,
        employees=totals.employees,
        devices=totals.devices,
        last_contact=totals.last_contact,
        storage_bytes=totals.storage_bytes,
        plan=states[id],
        owners=[Contact(full_name=name, email=email) for name, email in owners],
        subscriptions=[
            SubscriptionRow(
                id=row.id,
                plan_name=plans[row.plan_id],
                status=row.status,
                seats=row.seats,
                access_from=row.access_from,
                access_until=row.access_until,
                created_at=row.created_at,
            )
            for row in sorted(rows, key=lambda r: r.created_at, reverse=True)
        ],
        invoices=[InvoiceOut.model_validate(row) for row in invoices],
        usage=[UsageDay.model_validate(row) for row in usage],
        support=await service.support_list(db, id),
    )


@router.patch("/organizations/{id}")
async def change_organization_status(
    id: uuid.UUID, body: StatusIn, request: Request, db: DbSession, staff: Staff
) -> AdminOrganizationDetail:
    """Suspend an organization, or end that. Nobody can use a suspended one, and agents pause."""
    organization = await _enter(db, id, lock=True)
    if organization.status != body.status:
        organization.status = body.status
        action = "organization_suspended" if body.status == "suspended" else "organization_restored"
        record(
            db, request, staff, action, org_id=id, target_type="organization", target_id=id,
            reason=body.reason,
        )  # fmt: skip
        await db.flush()
    return await get_organization(id, db, staff)


@router.post("/organizations/{id}/plan")
async def give_plan(
    id: uuid.UUID, body: GrantIn, request: Request, db: DbSession, staff: Staff
) -> AdminOrganizationDetail:
    """Give a plan without a payment provider, such as Enterprise or a longer trial."""
    await _enter(db, id)
    plan, row = await billing.grant(db, id, body.plan, body.seats, body.until)
    record(
        db,
        request,
        staff,
        "plan_given",
        org_id=id,
        target_type="subscription",
        target_id=row.id,
        reason=body.reason,
        details={"plan": plan.key, "seats": body.seats, "until": body.until.isoformat()},
    )
    await db.flush()
    return await get_organization(id, db, staff)


@router.post("/organizations/{id}/plan/end")
async def end_plan(
    id: uuid.UUID, body: ReasonIn, request: Request, db: DbSession, staff: Staff
) -> AdminOrganizationDetail:
    """End a trial or an individual plan now. A paid one can only be cancelled by its customer."""
    await _enter(db, id)
    row = await billing.end_grant(db, id)
    record(
        db, request, staff, "plan_ended", org_id=id, target_type="subscription", target_id=row.id,
        reason=body.reason,
    )  # fmt: skip
    await db.flush()
    return await get_organization(id, db, staff)


@router.post("/organizations/{id}/support-access", status_code=201)
async def ask_for_support_access(
    id: uuid.UUID, body: SupportIn, request: Request, db: DbSession, staff: Staff
) -> SupportOut:
    """Ask an organization to let the caller look in. Its administrators decide."""
    await _enter(db, id)
    now = datetime.now(UTC)
    open_ones = [s for s in await service.support_list(db, id) if s.status != "ended"]
    if len(open_ones) >= 5:
        raise ApiError(409, "too_many_requests", "There are five open requests already.")
    access = SupportAccess(
        id=uuid.uuid4(),
        organization_id=id,
        requested_by=staff.id,
        reason=body.reason,
        hours=body.hours,
        answer_until=now + ANSWER_WITHIN,
        created_at=now,
    )
    db.add(access)
    record(
        db,
        request,
        staff,
        "support_requested",
        org_id=id,
        target_type="support_access",
        target_id=access.id,
        reason=body.reason,
        details={"hours": body.hours},
    )
    await db.flush()
    await db.run_sync(
        notify,
        id,
        "support_access",
        {"reason": body.reason, "hours": body.hours},
        key=f"support:{access.id}",
    )
    return next(s for s in await service.support_list(db, id) if s.id == access.id)


# Plans


def _plan(plan: SubscriptionPlan, prices: list[PlanPrice]) -> AdminPlan:
    fields = AdminPlan.model_fields.keys() - {"features", "prices"}
    return AdminPlan(
        **{f: getattr(plan, f) for f in fields},
        features=[Feature(f) for f in plan.features],
        prices=[AdminPrice.model_validate(p) for p in prices],
    )


async def _prices(db: DbSession, plan_id: uuid.UUID | None = None) -> list[PlanPrice]:
    query = select(PlanPrice).order_by(
        PlanPrice.is_active.desc(), PlanPrice.interval, PlanPrice.created_at.desc()
    )
    return list(await db.scalars(query.where(PlanPrice.plan_id == plan_id) if plan_id else query))


async def _find_plan(db: DbSession, key: str) -> SubscriptionPlan:
    plan = await db.scalar(select(SubscriptionPlan).where(SubscriptionPlan.key == key))
    if plan is None:
        raise not_found("The plan")
    return plan


@router.get("/plans")
async def list_all_plans(db: DbSession, staff: Staff) -> list[AdminPlan]:
    prices = await _prices(db)
    plans = await db.scalars(
        select(SubscriptionPlan).order_by(SubscriptionPlan.position, SubscriptionPlan.key)
    )
    return [_plan(plan, [p for p in prices if p.plan_id == plan.id]) for plan in plans]


@router.post("/plans", status_code=201)
async def create_plan(body: PlanIn, request: Request, db: DbSession, staff: Staff) -> AdminPlan:
    plan = SubscriptionPlan(
        id=uuid.uuid4(), **{**body.model_dump(), "features": sorted(body.features)}
    )
    db.add(plan)
    try:
        await db.flush()
    except IntegrityError as error:
        raise ApiError(409, "key_taken", "There is a plan with this key already.") from error
    details = body.model_dump(mode="json")
    record(
        db, request, staff, "plan_created", target_type="plan", target_id=plan.key, details=details
    )
    return _plan(plan, [])


@router.patch("/plans/{key}")
async def change_plan(
    key: str, body: PlanPatch, request: Request, db: DbSession, staff: Staff
) -> AdminPlan:
    """Works at once for everyone who has this plan."""
    plan = await _find_plan(db, key)
    changes = {}
    for name, value in body.changes().items():
        value = sorted(value) if name == "features" else value
        if (before := getattr(plan, name)) != value:
            changes[name] = {"from": before, "to": value}
            setattr(plan, name, value)
    if changes:
        record(
            db, request, staff, "plan_changed", target_type="plan", target_id=key, details=changes
        )
        await db.flush()
    return _plan(plan, await _prices(db, plan.id))


@router.post("/plans/{key}/prices")
async def set_price(
    key: str, body: PriceIn, request: Request, db: DbSession, staff: Staff
) -> AdminPlan:
    """A new price for new customers. Whoever pays the old one goes on paying that."""
    plan = await _find_plan(db, key)
    old = next(
        (p for p in await _prices(db, plan.id) if p.is_active and p.interval == body.interval), None
    )
    if old is None and body.amount is None:
        raise not_found("The price")
    if old:
        old.is_active = False
        await db.flush()
    if body.amount is not None:
        db.add(
            PlanPrice(
                id=uuid.uuid4(),
                plan_id=plan.id,
                interval=body.interval,
                amount=body.amount,
                currency=body.currency,
                is_active=True,
            )
        )
    record(
        db,
        request,
        staff,
        "price_changed",
        target_type="plan",
        target_id=key,
        details={
            "interval": body.interval,
            "amount": {"from": old.amount if old else None, "to": body.amount},
            "currency": body.currency,
        },
    )
    try:
        await db.flush()
    except IntegrityError as error:
        raise ApiError(409, "conflict", "Someone else has just changed this price.") from error
    return _plan(plan, await _prices(db, plan.id))


# People


@router.get("/users")
async def list_users(
    db: DbSession,
    staff: Staff,
    page: Pagination,
    search: Search = None,
    disabled: bool | None = None,
) -> Page[AdminUser]:
    query = select(User, PlatformAdmin.user_id).outerjoin(
        PlatformAdmin, PlatformAdmin.user_id == User.id
    )
    if search:
        query = query.where(
            or_(
                User.email.contains(search.lower(), autoescape=True),
                User.full_name.icontains(search, autoescape=True),
            )
        )
    if disabled is not None:
        is_disabled = User.disabled_at.is_not(None)
        query = query.where(is_disabled if disabled else ~is_disabled)
    total = await db.scalar(query.with_only_columns(func.count(), maintain_column_froms=True))
    rows = await db.execute(
        query.order_by(User.created_at.desc(), User.id).offset(page.offset).limit(page.page_size)
    )
    return Page(
        items=[_user(user, admin is not None) for user, admin in rows],
        total=total or 0,
        page=page.page,
        page_size=page.page_size,
    )


def _user(user: User, is_admin: bool) -> AdminUser:
    return AdminUser(
        id=user.id,
        full_name=user.full_name,
        email=user.email,
        created_at=user.created_at,
        last_login_at=user.last_login_at,
        email_verified=user.email_verified_at is not None,
        disabled=user.disabled_at is not None,
        is_platform_admin=is_admin,
    )


@router.patch("/users/{id}")
async def change_user(
    id: uuid.UUID, body: UserIn, request: Request, db: DbSession, staff: Staff
) -> AdminUser:
    """Disable an account, or end that. Its sessions end at once."""
    user = await db.get(User, id, with_for_update=True)
    if user is None:
        raise not_found("The account")
    if await db.get(PlatformAdmin, id):
        raise ApiError(
            409, "is_staff", "This account belongs to the platform's staff. Remove that first."
        )
    if (user.disabled_at is not None) != body.disabled:
        user.disabled_at = datetime.now(UTC) if body.disabled else None
        if body.disabled:
            await revoke_sessions(db, id, "account_disabled")
        action = "account_disabled" if body.disabled else "account_enabled"
        record(db, request, staff, action, target_type="user", target_id=id, reason=body.reason)
        await db.flush()
    return _user(user, False)


# History


@router.get("/audit-logs")
async def list_actions(
    db: DbSession,
    staff: Staff,
    page: Pagination,
    action: Annotated[str | None, Query(max_length=80)] = None,
    organization_id: Annotated[uuid.UUID | None, Query(alias="about")] = None,
    since: AwareDatetime | None = None,
) -> Page[ActionOut]:
    """What the staff of the platform did. Nobody can change or delete it here."""
    query = select(AdminAction, User.full_name).outerjoin(
        User, User.id == AdminAction.actor_user_id
    )
    if action:
        query = query.where(AdminAction.action == action)
    if organization_id:
        query = query.where(AdminAction.organization_id == organization_id)
    if since:
        query = query.where(AdminAction.created_at >= since)
    total = await db.scalar(query.with_only_columns(func.count(), maintain_column_froms=True))
    rows = await db.execute(
        query.order_by(AdminAction.created_at.desc(), AdminAction.id)
        .offset(page.offset)
        .limit(page.page_size)
    )
    fields = ActionOut.model_fields.keys() - {"actor_name"}
    return Page(
        items=[
            ActionOut(**{f: getattr(entry, f) for f in fields}, actor_name=name)
            for entry, name in rows
        ],
        total=total or 0,
        page=page.page,
        page_size=page.page_size,
    )
