import uuid
from datetime import datetime
from enum import StrEnum

from sqlalchemy import (
    ARRAY,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, IdMixin, TimestampMixin


class _TenantRow:
    organization_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), index=True
    )


class MonitoringPolicy(_TenantRow, IdMixin, TimestampMixin, Base):
    """What the agent may record. Their own policy wins, then the team's, then the default."""

    __tablename__ = "monitoring_policies"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        UniqueConstraint("organization_id", "name"),
        Index(
            "uq_monitoring_policies_one_default",
            "organization_id",
            unique=True,
            postgresql_where=text("is_default"),
        ),
        CheckConstraint("idle_after_minutes BETWEEN 1 AND 60", name="idle_after_minutes"),
        CheckConstraint("screenshot_seconds BETWEEN 60 AND 3600", name="screenshot_seconds"),
        CheckConstraint("screenshot_keep_days BETWEEN 1 AND 365", name="screenshot_keep_days"),
        CheckConstraint(
            "record_activity OR NOT (record_applications OR record_websites OR take_screenshots)",
            name="usage_needs_activity",
        ),
    )

    name: Mapped[str] = mapped_column(String(80))
    is_default: Mapped[bool] = mapped_column(Boolean, default=False)
    # Everything is off until an administrator turns it on.
    record_activity: Mapped[bool] = mapped_column(Boolean, default=False)
    record_applications: Mapped[bool] = mapped_column(Boolean, default=False)
    record_websites: Mapped[bool] = mapped_column(Boolean, default=False)
    take_screenshots: Mapped[bool] = mapped_column(Boolean, default=False)
    screenshot_seconds: Mapped[int] = mapped_column(Integer, default=120)
    screenshot_keep_days: Mapped[int] = mapped_column(Integer, default=30)
    only_scheduled_hours: Mapped[bool] = mapped_column(Boolean, default=True)
    idle_after_minutes: Mapped[int] = mapped_column(Integer, default=5)
    # Program files such as "keepass.exe" and domains such as "bank.example".
    excluded_applications: Mapped[list[str]] = mapped_column(ARRAY(String(100)), default=list)
    excluded_websites: Mapped[list[str]] = mapped_column(ARRAY(String(253)), default=list)


class PolicyAssignment(_TenantRow, IdMixin, Base):
    __tablename__ = "policy_assignments"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "policy_id"],
            ["monitoring_policies.organization_id", "monitoring_policies.id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["organization_id", "team_id"],
            ["teams.organization_id", "teams.id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["organization_id", "employee_id"],
            ["employees.organization_id", "employees.id"],
            ondelete="CASCADE",
        ),
        CheckConstraint("num_nonnulls(team_id, employee_id) = 1", name="one_target"),
    )

    policy_id: Mapped[uuid.UUID] = mapped_column(index=True)
    team_id: Mapped[uuid.UUID | None] = mapped_column(unique=True)
    employee_id: Mapped[uuid.UUID | None] = mapped_column(unique=True)


class ActivityKind(StrEnum):
    ACTIVE = "active"
    IDLE = "idle"
    BREAK = "break"


class UsageKind(StrEnum):
    APPLICATION = "application"
    WEBSITE = "website"


class _Span(_TenantRow):
    """A stretch of time reported by a device, which also chooses the ID."""

    # Without the index of the other tables, because the one with the time covers it.
    organization_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE")
    )
    device_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    employee_id: Mapped[uuid.UUID] = mapped_column()
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ended_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


def _span_constraints(kinds: type[StrEnum]) -> tuple[ForeignKeyConstraint | CheckConstraint, ...]:
    return (
        ForeignKeyConstraint(
            ["organization_id", "device_id"],
            ["devices.organization_id", "devices.id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["organization_id", "employee_id"],
            ["employees.organization_id", "employees.id"],
        ),
        CheckConstraint("ended_at > started_at", name="positive"),
        CheckConstraint(
            "kind IN ({})".format(", ".join(f"'{kind}'" for kind in kinds)), name="kind"
        ),
    )


class ActivitySpan(_Span, Base):
    __tablename__ = "activity_spans"
    __table_args__ = (
        *_span_constraints(ActivityKind),
        Index(None, "employee_id", "started_at"),
        Index(None, "organization_id", "started_at"),
    )

    kind: Mapped[str] = mapped_column(String(10))


class UsageSpan(_Span, Base):
    """The program or the website domain in the foreground. Never a title or a full address."""

    __tablename__ = "usage_spans"
    __table_args__ = (
        *_span_constraints(UsageKind),
        Index(None, "employee_id", "started_at"),
        Index(None, "organization_id", "started_at"),
    )

    kind: Mapped[str] = mapped_column(String(12))
    name: Mapped[str] = mapped_column(String(253))
