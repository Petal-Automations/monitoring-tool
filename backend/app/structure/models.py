"""How an organization is arranged: departments, teams, locations, schedules and holidays."""

import uuid
from datetime import date, time

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Time,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base, IdMixin, TimestampMixin


class _TenantMixin(IdMixin, TimestampMixin):
    organization_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE")
    )


class Department(_TenantMixin, Base):
    __tablename__ = "departments"
    __table_args__ = (
        UniqueConstraint("organization_id", "name"),
        UniqueConstraint("organization_id", "id"),
    )

    name: Mapped[str] = mapped_column(String(80))


class Location(_TenantMixin, Base):
    __tablename__ = "locations"
    __table_args__ = (
        UniqueConstraint("organization_id", "name"),
        UniqueConstraint("organization_id", "id"),
    )

    name: Mapped[str] = mapped_column(String(80))
    timezone: Mapped[str] = mapped_column(String(64))


class Team(_TenantMixin, Base):
    __tablename__ = "teams"
    __table_args__ = (
        UniqueConstraint("organization_id", "name"),
        UniqueConstraint("organization_id", "id"),
        ForeignKeyConstraint(
            ["organization_id", "department_id"], ["departments.organization_id", "departments.id"]
        ),
    )

    name: Mapped[str] = mapped_column(String(80))
    department_id: Mapped[uuid.UUID | None] = mapped_column(index=True)


class TeamLead(Base):
    """Gives an employee's account access to the records of one team."""

    __tablename__ = "team_leads"
    __table_args__ = (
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
    )

    team_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    employee_id: Mapped[uuid.UUID] = mapped_column(primary_key=True, index=True)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE")
    )


class WorkSchedule(_TenantMixin, Base):
    __tablename__ = "work_schedules"
    __table_args__ = (
        UniqueConstraint("organization_id", "name"),
        UniqueConstraint("organization_id", "id"),
        Index(
            "uq_work_schedules_one_default",
            "organization_id",
            unique=True,
            postgresql_where=text("is_default"),
        ),
        CheckConstraint("grace_minutes BETWEEN 0 AND 120", name="grace_minutes"),
    )

    name: Mapped[str] = mapped_column(String(80))
    # Applies to every employee who has no schedule of their own.
    is_default: Mapped[bool] = mapped_column(Boolean, default=False)
    grace_minutes: Mapped[int] = mapped_column(Integer, default=10)

    days: Mapped[list["WorkScheduleDay"]] = relationship(
        lazy="selectin",
        order_by="WorkScheduleDay.weekday",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class WorkScheduleDay(Base):
    """Working hours on one weekday, in the employee's local time.

    An end time at or before the start time means that the shift ends on the next day.
    """

    __tablename__ = "work_schedule_days"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "schedule_id"],
            ["work_schedules.organization_id", "work_schedules.id"],
            ondelete="CASCADE",
        ),
        CheckConstraint("weekday BETWEEN 0 AND 6", name="weekday"),
        CheckConstraint("break_minutes BETWEEN 0 AND 240", name="break_minutes"),
    )

    schedule_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    weekday: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE")
    )
    start_time: Mapped[time] = mapped_column(Time)
    end_time: Mapped[time] = mapped_column(Time)
    break_minutes: Mapped[int] = mapped_column(Integer)


class Holiday(_TenantMixin, Base):
    __tablename__ = "holidays"
    __table_args__ = (
        UniqueConstraint(
            "organization_id", "day", "location_id", postgresql_nulls_not_distinct=True
        ),
        ForeignKeyConstraint(
            ["organization_id", "location_id"], ["locations.organization_id", "locations.id"]
        ),
    )

    day: Mapped[date] = mapped_column(Date)
    name: Mapped[str] = mapped_column(String(80))
    # Null means that the holiday applies at every location.
    location_id: Mapped[uuid.UUID | None] = mapped_column()
