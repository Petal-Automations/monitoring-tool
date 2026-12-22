from datetime import UTC, datetime, timedelta
from typing import Annotated, Any
from uuid import UUID

from fastapi import Depends, Request

from app.admin.models import AdminAction, PlatformAdmin
from app.audit import service as audit
from app.auth.deps import DbSession, SignedIn, require_second_factor
from app.auth.models import User, UserSession
from app.core.errors import ApiError, not_found
from app.core.logging import get_logger

log = get_logger(__name__)

# Staff can see every organization, so a forgotten browser must not keep that open for weeks.
FRESH = timedelta(hours=12)


async def _staff(request: Request, db: DbSession, current: SignedIn) -> User:
    if await db.get(PlatformAdmin, current.user.id) is None:
        log.warning("platform_area_refused", user_id=str(current.user.id))
        # The same answer as for an address that does not exist.
        raise not_found("The page")
    require_second_factor(current)
    session = await db.get_one(UserSession, current.session_id)
    if session.created_at < datetime.now(UTC) - FRESH:
        raise ApiError(
            403, "sign_in_again", "Sign out and in again. This area asks for that every 12 hours."
        )
    return current.user


Staff = Annotated[User, Depends(_staff)]


def record(
    db: DbSession,
    request: Request,
    staff: User,
    action: str,
    *,
    org_id: UUID | None = None,
    target_type: str | None = None,
    target_id: UUID | str | None = None,
    reason: str | None = None,
    details: dict[str, Any] | None = None,
) -> None:
    """Record it for the platform, and for the organization as well if it is about one.

    The context of that organization has to be set already.
    """
    db.add(
        AdminAction(
            actor_user_id=staff.id,
            action=action,
            organization_id=org_id,
            target_type=target_type,
            target_id=str(target_id) if target_id else None,
            reason=reason,
            details=details or {},
            ip_address=audit.client_ip(request),
            request_id=request.state.request_id,
        )
    )
    if org_id:
        audit.record(
            db,
            request,
            f"platform.{action}",
            actor_id=staff.id,
            org_id=org_id,
            target_type="organization",
            target_id=org_id,
            details={**(details or {}), **({"reason": reason} if reason else {})},
        )
