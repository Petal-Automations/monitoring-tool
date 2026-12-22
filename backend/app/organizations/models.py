import uuid
from datetime import datetime
from enum import StrEnum

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base, IdMixin, TimestampMixin
from app.organizations.permissions import ALL_PERMISSIONS, OWNER_ROLE, Permission


class OrganizationStatus(StrEnum):
    ACTIVE = "active"
    SUSPENDED = "suspended"


class Organization(IdMixin, TimestampMixin, Base):
    __tablename__ = "organizations"
    __table_args__ = (CheckConstraint("status IN ('active', 'suspended')", name="status"),)

    name: Mapped[str] = mapped_column(String(120))
    slug: Mapped[str] = mapped_column(String(80), unique=True)
    status: Mapped[str] = mapped_column(String(20), default=OrganizationStatus.ACTIVE)
    # An owner asked for it. Until then it can be taken back.
    delete_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class OrganizationSettings(TimestampMixin, Base):
    __tablename__ = "organization_settings"
    __table_args__ = (
        CheckConstraint("week_start BETWEEN 0 AND 6", name="week_start"),
        CheckConstraint("activity_keep_days BETWEEN 30 AND 3650", name="activity_keep_days"),
        CheckConstraint("attendance_keep_days BETWEEN 30 AND 3650", name="attendance_keep_days"),
        # The days are made from the activity, so they are never deleted before it.
        CheckConstraint(
            "attendance_keep_days IS NULL OR "
            "(activity_keep_days IS NOT NULL AND attendance_keep_days >= activity_keep_days)",
            name="attendance_after_activity",
        ),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), primary_key=True
    )
    # Timestamps are stored in UTC. Reports convert to this IANA zone.
    timezone: Mapped[str] = mapped_column(String(64), default="UTC")
    week_start: Mapped[int] = mapped_column(Integer, default=0)  # 0 is Monday
    privacy_contact_email: Mapped[str | None] = mapped_column(String(254))
    # Nothing is deleted by time where these are empty.
    activity_keep_days: Mapped[int | None] = mapped_column(Integer)
    attendance_keep_days: Mapped[int | None] = mapped_column(Integer)
    # A change of the two above starts to delete only after this moment.
    delete_from: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Role(IdMixin, TimestampMixin, Base):
    __tablename__ = "roles"
    __table_args__ = (
        UniqueConstraint("organization_id", "key"),
        # Lets memberships use a composite foreign key, so a role of another tenant is impossible.
        UniqueConstraint("organization_id", "id"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE")
    )
    key: Mapped[str] = mapped_column(String(60))
    name: Mapped[str] = mapped_column(String(80))
    is_system: Mapped[bool] = mapped_column(Boolean, default=False)
    permissions: Mapped[list[str]] = mapped_column(ARRAY(String(60)))

    @property
    def effective_permissions(self) -> frozenset[Permission]:
        """Owners always hold every permission, so an organization cannot lock itself out."""
        if self.key == OWNER_ROLE:
            return ALL_PERMISSIONS
        return frozenset(p for p in ALL_PERMISSIONS if p.value in self.permissions)


class OrganizationMembership(IdMixin, TimestampMixin, Base):
    __tablename__ = "organization_memberships"
    __table_args__ = (
        UniqueConstraint("organization_id", "user_id"),
        ForeignKeyConstraint(["organization_id", "role_id"], ["roles.organization_id", "roles.id"]),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE")
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    role_id: Mapped[uuid.UUID] = mapped_column(index=True)

    role: Mapped[Role] = relationship(lazy="raise", viewonly=True)
