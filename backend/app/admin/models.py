import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Integer, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, CreatedAtMixin, IdMixin


class PlatformAdmin(CreatedAtMixin, Base):
    """Staff of the platform. Only the owner of the database can add someone. See ``app.admin.cli``.

    The application can read this table and not write it, so no mistake in an endpoint can ever
    make someone an administrator of the platform.
    """

    __tablename__ = "platform_admins"

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )


class AdminAction(IdMixin, CreatedAtMixin, Base):
    """What the staff of the platform did. Append-only, and visible only to that staff."""

    __tablename__ = "admin_actions"
    __table_args__ = (Index(None, "created_at"), Index(None, "organization_id", "created_at"))

    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    action: Mapped[str] = mapped_column(String(80))
    organization_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("organizations.id", ondelete="SET NULL")
    )
    target_type: Mapped[str | None] = mapped_column(String(40))
    target_id: Mapped[str | None] = mapped_column(String(64))
    reason: Mapped[str | None] = mapped_column(String(500))
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    ip_address: Mapped[str | None] = mapped_column(String(45))
    request_id: Mapped[str | None] = mapped_column(String(64))


class SupportAccess(IdMixin, CreatedAtMixin, Base):
    """A request to look into one organization. It works only after that organization agreed."""

    __tablename__ = "support_access"
    __table_args__ = (
        CheckConstraint("hours BETWEEN 1 AND 72", name="hours"),
        CheckConstraint("(approved_at IS NULL) = (expires_at IS NULL)", name="approval"),
        Index(None, "organization_id", "created_at"),
        Index(None, "requested_by", "expires_at"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE")
    )
    requested_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    reason: Mapped[str] = mapped_column(String(500))
    hours: Mapped[int] = mapped_column(Integer)
    # Without an answer, the request is void after this.
    answer_until: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    approved_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Refused, withdrawn or ended early.
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ended_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))


class JobRun(Base):
    """The last runs of a regular job, so that one that stopped working is noticed."""

    __tablename__ = "job_runs"

    name: Mapped[str] = mapped_column(String(80), primary_key=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    succeeded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    failed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error: Mapped[str | None] = mapped_column(String(80))
    seconds: Mapped[float | None] = mapped_column()
