import uuid
from typing import Any

from fastapi import Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.models import AuditLog


def client_ip(request: Request) -> str | None:
    """Peer address. Uvicorn applies X-Forwarded-For only from FORWARDED_ALLOW_IPS peers."""
    return request.client.host if request.client else None


def record(
    db: AsyncSession,
    request: Request | None,
    action: str,
    *,
    actor_id: uuid.UUID | None = None,
    org_id: uuid.UUID | None = None,
    target_type: str | None = None,
    target_id: uuid.UUID | None = None,
    details: dict[str, Any] | None = None,
) -> None:
    """Add an audit row to the caller's transaction, so that both commit together.

    Without a request, a scheduled job did it on behalf of the actor.
    """
    db.add(
        AuditLog(
            organization_id=org_id,
            actor_user_id=actor_id,
            action=action,
            target_type=target_type,
            target_id=str(target_id) if target_id else None,
            ip_address=client_ip(request) if request else None,
            request_id=request.state.request_id if request else None,
            details=details or {},
        )
    )
