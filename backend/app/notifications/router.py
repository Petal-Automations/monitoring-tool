from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert

from app.auth.deps import DbSession, TenantContext, tenant_with
from app.core.errors import forbidden
from app.notifications.kinds import KINDS, allowed_kinds
from app.notifications.models import Notification, NotificationSetting
from app.notifications.schemas import (
    NotificationOut,
    NotificationSettingIn,
    NotificationSettingOut,
    NotificationsOut,
    ReadIn,
)
from app.organizations.permissions import Permission

router = APIRouter(prefix="/notifications", tags=["notifications"])

Member = Annotated[TenantContext, Depends(tenant_with(Permission.ORGANIZATION_READ))]


def _own(tenant: TenantContext):  # type: ignore[no-untyped-def]
    """The caller's messages that their role still covers."""
    return (
        Notification.organization_id == tenant.org_id,
        Notification.user_id == tenant.user.id,
        Notification.in_app.is_(True),
        Notification.kind.in_(allowed_kinds(tenant.permissions)),
    )


@router.get("")
async def list_notifications(
    db: DbSession,
    tenant: Member,
    before: datetime | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 30,
) -> NotificationsOut:
    """The caller's messages, newest first. They are deleted after 90 days."""
    query = select(Notification).where(*_own(tenant))
    if before:
        query = query.where(Notification.created_at < before)
    rows = await db.scalars(
        query.order_by(Notification.created_at.desc(), Notification.id).limit(limit)
    )
    unread = await db.scalar(
        select(func.count())
        .select_from(Notification)
        .where(*_own(tenant), Notification.read_at.is_(None))
    )
    items = []
    for row in rows:
        message = KINDS[row.kind].describe(row.params)
        items.append(
            NotificationOut.model_validate(
                {
                    "id": row.id,
                    "kind": row.kind,
                    "title": message.title,
                    "text": message.text,
                    "path": message.path,
                    "created_at": row.created_at,
                    "read_at": row.read_at,
                }
            )
        )
    return NotificationsOut(unread=unread or 0, items=items)


@router.post("/read", status_code=204)
async def mark_notifications_read(body: ReadIn, db: DbSession, tenant: Member) -> Response:
    query = update(Notification).where(*_own(tenant), Notification.read_at.is_(None))
    if body.ids is not None:
        query = query.where(Notification.id.in_(body.ids))
    await db.execute(query.values(read_at=datetime.now(UTC)))
    return Response(status_code=204)


@router.get("/settings")
async def get_notification_settings(db: DbSession, tenant: Member) -> list[NotificationSettingOut]:
    """How the caller hears about each kind of message that their role covers."""
    chosen = {
        row.kind: row
        for row in await db.scalars(
            select(NotificationSetting).where(
                NotificationSetting.organization_id == tenant.org_id,
                NotificationSetting.user_id == tenant.user.id,
            )
        )
    }
    found = []
    for kind in allowed_kinds(tenant.permissions):
        ways = chosen.get(kind, KINDS[kind])
        found.append(
            NotificationSettingOut.model_validate(
                {"kind": kind, "in_app": ways.in_app, "email": ways.email}
            )
        )
    return found


@router.patch("/settings")
async def change_notification_setting(
    body: NotificationSettingIn, db: DbSession, tenant: Member
) -> list[NotificationSettingOut]:
    if body.kind not in allowed_kinds(tenant.permissions):
        raise forbidden()
    ways = {"in_app": body.in_app, "email": body.email}
    await db.execute(
        insert(NotificationSetting)
        .values(organization_id=tenant.org_id, user_id=tenant.user.id, kind=body.kind, **ways)
        .on_conflict_do_update(index_elements=["organization_id", "user_id", "kind"], set_=ways)
    )
    return await get_notification_settings(db, tenant)
