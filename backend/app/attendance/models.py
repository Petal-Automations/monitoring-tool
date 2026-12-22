import uuid
from datetime import date, datetime

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, CreatedAtMixin, IdMixin


class _TenantRow:
    organization_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), index=True
    )


def _employee_fk() -> ForeignKeyConstraint:
    return ForeignKeyConstraint(
        ["organization_id", "employee_id"], ["employees.organization_id", "employees.id"]
    )


class AttendanceRecord(_TenantRow, Base):
    """One employee's working day, calculated from activity spans. It can always be rebuilt."""

    __tablename__ = "attendance_records"
    __table_args__ = (_employee_fk(), Index(None, "organization_id", "day"))

    employee_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    day: Mapped[date] = mapped_column(Date, primary_key=True)
    first_in: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_out: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    active_seconds: Mapped[int] = mapped_column(Integer)
    idle_seconds: Mapped[int] = mapped_column(Integer)
    break_seconds: Mapped[int] = mapped_column(Integer)
    # Against the schedule on the day itself, so that a later change does not rewrite history.
    expected_start: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    late_seconds: Mapped[int] = mapped_column(Integer, default=0)


class AttendanceAdjustment(_TenantRow, IdMixin, CreatedAtMixin, Base):
    """A correction by a person. The latest one for a day applies, and all of them stay."""

    __tablename__ = "attendance_adjustments"
    __table_args__ = (
        _employee_fk(),
        CheckConstraint("last_out > first_in", name="positive"),
        Index(None, "employee_id", "day"),
    )

    employee_id: Mapped[uuid.UUID] = mapped_column()
    day: Mapped[date] = mapped_column(Date)
    first_in: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_out: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    reason: Mapped[str] = mapped_column(String(300))
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )


class LeaveRecord(_TenantRow, IdMixin, CreatedAtMixin, Base):
    """Approved time off in whole days. There is no field for the reason, which is often private."""

    __tablename__ = "leave_records"
    __table_args__ = (
        _employee_fk(),
        CheckConstraint("last_day >= first_day", name="order"),
        CheckConstraint("kind IN ('paid', 'unpaid')", name="kind"),
        Index(None, "employee_id", "first_day"),
    )

    employee_id: Mapped[uuid.UUID] = mapped_column()
    first_day: Mapped[date] = mapped_column(Date)
    last_day: Mapped[date] = mapped_column(Date)
    kind: Mapped[str] = mapped_column(String(10))
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
