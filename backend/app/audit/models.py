import uuid
from typing import Any

from sqlalchemy import ForeignKey, Index, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, CreatedAtMixin, IdMixin


class AuditLog(IdMixin, CreatedAtMixin, Base):
    """Append-only record. The application role holds no UPDATE or DELETE grant on this table."""

    __tablename__ = "audit_logs"
    __table_args__ = (
        Index(None, "organization_id", "created_at"),
        Index(None, "actor_user_id", "created_at"),
    )

    # Reading defaults back needs RETURNING, which row-level security refuses for account events.
    __mapper_args__ = {"eager_defaults": False}  # noqa: RUF012

    # Null for account events that belong to no tenant, such as a sign-in.
    organization_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("organizations.id", ondelete="RESTRICT")
    )
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    action: Mapped[str] = mapped_column(String(80))
    target_type: Mapped[str | None] = mapped_column(String(40))
    target_id: Mapped[str | None] = mapped_column(String(64))
    ip_address: Mapped[str | None] = mapped_column(String(45))
    request_id: Mapped[str | None] = mapped_column(String(64))
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
