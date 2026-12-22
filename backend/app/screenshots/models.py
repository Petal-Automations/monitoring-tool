import uuid
from datetime import datetime
from enum import StrEnum

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    LargeBinary,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, IdMixin


class ScreenshotStatus(StrEnum):
    # The device may upload it, and nobody can see it.
    WAITING = "waiting"
    # The server has checked the image.
    STORED = "stored"


class Screenshot(Base):
    """What is known about an image. The image itself is only in object storage."""

    __tablename__ = "screenshots"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        ForeignKeyConstraint(
            ["organization_id", "device_id"],
            ["devices.organization_id", "devices.id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["organization_id", "employee_id"], ["employees.organization_id", "employees.id"]
        ),
        CheckConstraint("status IN ('waiting', 'stored')", name="status"),
        CheckConstraint("size_bytes > 0 AND width > 0 AND height > 0", name="positive"),
        Index(None, "employee_id", "taken_at"),
        Index(None, "expires_at"),
        Index(
            "ix_screenshots_unconfirmed",
            "created_at",
            postgresql_where=text("status = 'waiting'"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), index=True
    )
    device_id: Mapped[uuid.UUID] = mapped_column()
    employee_id: Mapped[uuid.UUID] = mapped_column()
    # The policy that allowed it. A policy can be deleted while its images are still kept.
    policy_id: Mapped[uuid.UUID] = mapped_column(index=True)
    taken_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # The program in front, only when the policy records programs.
    program: Mapped[str | None] = mapped_column(String(253))
    storage_key: Mapped[str] = mapped_column(String(200), unique=True)
    sha256: Mapped[bytes] = mapped_column(LargeBinary(32))
    size_bytes: Mapped[int] = mapped_column(Integer)
    width: Mapped[int] = mapped_column(Integer)
    height: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(10), default=ScreenshotStatus.WAITING)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class ScreenshotView(IdMixin, Base):
    """Who opened which image. It outlives the image, so there is no foreign key."""

    __tablename__ = "screenshot_views"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "employee_id"],
            ["employees.organization_id", "employees.id"],
            ondelete="CASCADE",
        ),
        Index(None, "screenshot_id", "viewed_at"),
        Index(None, "organization_id", "viewed_at"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE")
    )
    screenshot_id: Mapped[uuid.UUID] = mapped_column()
    # Whose screen it shows, and who looked at it.
    employee_id: Mapped[uuid.UUID] = mapped_column()
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    taken_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    viewed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )
