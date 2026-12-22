import uuid
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query
from pydantic import AwareDatetime, BaseModel
from sqlalchemy import func, select

from app.audit.models import AuditLog
from app.auth.deps import DbSession, TenantContext, tenant_with
from app.auth.models import User
from app.core.pagination import Page, Pagination
from app.organizations.permissions import Permission

router = APIRouter(prefix="/audit-logs", tags=["audit"])


class AuditLogOut(BaseModel):
    id: uuid.UUID
    action: str
    actor_user_id: uuid.UUID | None
    actor_name: str | None
    target_type: str | None
    target_id: str | None
    ip_address: str | None
    details: dict[str, Any]
    created_at: datetime


@router.get("")
async def list_audit_logs(
    db: DbSession,
    tenant: Annotated[TenantContext, Depends(tenant_with(Permission.AUDIT_READ))],
    page: Pagination,
    action: Annotated[str | None, Query(max_length=80)] = None,
    actor_user_id: uuid.UUID | None = None,
    target_id: uuid.UUID | None = None,
    since: AwareDatetime | None = None,
    until: AwareDatetime | None = None,
) -> Page[AuditLogOut]:
    query = (
        select(AuditLog, User.full_name)
        .outerjoin(User, User.id == AuditLog.actor_user_id)
        .where(AuditLog.organization_id == tenant.org_id)
    )
    if action:
        query = query.where(AuditLog.action == action)
    if actor_user_id:
        query = query.where(AuditLog.actor_user_id == actor_user_id)
    if target_id:
        query = query.where(AuditLog.target_id == str(target_id))
    if since:
        query = query.where(AuditLog.created_at >= since)
    if until:
        query = query.where(AuditLog.created_at < until)
    total = await db.scalar(query.with_only_columns(func.count(), maintain_column_froms=True))
    rows = await db.execute(
        query.order_by(AuditLog.created_at.desc(), AuditLog.id)
        .offset(page.offset)
        .limit(page.page_size)
    )
    return Page(
        items=[
            AuditLogOut(
                id=entry.id,
                action=entry.action,
                actor_user_id=entry.actor_user_id,
                actor_name=name,
                target_type=entry.target_type,
                target_id=entry.target_id,
                ip_address=entry.ip_address,
                details=entry.details,
                created_at=entry.created_at,
            )
            for entry, name in rows
        ],
        total=total or 0,
        page=page.page,
        page_size=page.page_size,
    )
