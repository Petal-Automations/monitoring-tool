"""How an organization decides about support access."""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select

from app.admin.models import SupportAccess
from app.admin.schemas import SupportOut
from app.admin.service import support_list, support_status
from app.audit import service as audit
from app.auth.deps import DbSession, TenantContext, tenant_with
from app.core.errors import ApiError, not_found
from app.organizations.permissions import Permission

router = APIRouter(prefix="/support-access", tags=["support"])

Manager = Annotated[TenantContext, Depends(tenant_with(Permission.SUPPORT_MANAGE))]


class AnswerIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    answer: Literal["allow", "end"]


@router.get("")
async def list_support_access(db: DbSession, tenant: Manager) -> list[SupportOut]:
    """Requests of the platform's staff to look into this organization, newest first."""
    return await support_list(db, tenant.org_id)


@router.post("/{access_id}")
async def answer_support_access(
    access_id: uuid.UUID, body: AnswerIn, request: Request, db: DbSession, tenant: Manager
) -> SupportOut:
    """Allow a request, refuse it, or end an access that is open."""
    access = await db.scalar(
        select(SupportAccess)
        .where(SupportAccess.id == access_id, SupportAccess.organization_id == tenant.org_id)
        .with_for_update()
    )
    if access is None:
        raise not_found("The request")
    now = datetime.now(UTC)
    status = support_status(access, now)
    if status == "ended":
        raise ApiError(409, "already_ended", "This request has ended.")
    if body.answer == "end":
        access.ended_at, access.ended_by = now, tenant.user.id
    elif status == "waiting":
        if access.requested_by == tenant.user.id:
            raise ApiError(403, "own_request", "Someone else has to answer your own request.")
        access.approved_at, access.approved_by = now, tenant.user.id
        access.expires_at = now + timedelta(hours=access.hours)
    audit.record(
        db,
        request,
        "support.allowed" if body.answer == "allow" else "support.ended",
        actor_id=tenant.user.id,
        org_id=tenant.org_id,
        target_type="support_access",
        target_id=access.id,
        details={"hours": access.hours},
    )
    await db.flush()
    return next(s for s in await support_list(db, tenant.org_id) if s.id == access.id)
