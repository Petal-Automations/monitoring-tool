import uuid
from datetime import date, datetime
from enum import StrEnum

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, CreatedAtMixin, IdMixin, TimestampMixin


class EmployeeStatus(StrEnum):
    ACTIVE = "active"
    INACTIVE = "inactive"


class Employee(IdMixin, TimestampMixin, Base):
    """A person whose work the organization records. The sign-in account is linked separately."""

    __tablename__ = "employees"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        UniqueConstraint("organization_id", "user_id"),
        UniqueConstraint("organization_id", "work_email"),
        UniqueConstraint("organization_id", "employee_code"),
        CheckConstraint("work_email = lower(work_email)", name="work_email_lowercase"),
        CheckConstraint("status IN ('active', 'inactive')", name="status"),
        CheckConstraint("erase_at IS NULL OR status = 'inactive'", name="erase_inactive"),
        *(
            ForeignKeyConstraint(
                ["organization_id", column], [f"{table}.organization_id", f"{table}.id"]
            )
            for column, table in (
                ("department_id", "departments"),
                ("team_id", "teams"),
                ("location_id", "locations"),
                ("schedule_id", "work_schedules"),
            )
        ),
        Index(None, "organization_id", "status", "full_name"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE")
    )
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    full_name: Mapped[str] = mapped_column(String(120))
    work_email: Mapped[str] = mapped_column(String(254))
    employee_code: Mapped[str | None] = mapped_column(String(40))
    job_title: Mapped[str | None] = mapped_column(String(80))
    department_id: Mapped[uuid.UUID | None] = mapped_column(index=True)
    team_id: Mapped[uuid.UUID | None] = mapped_column(index=True)
    location_id: Mapped[uuid.UUID | None] = mapped_column()
    schedule_id: Mapped[uuid.UUID | None] = mapped_column()
    hired_on: Mapped[date | None] = mapped_column(Date)
    # The day on which the person was deactivated. Reports about earlier days still include them.
    left_on: Mapped[date | None] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(20), default=EmployeeStatus.ACTIVE)
    # Everything about the person is deleted then. Only for inactive people.
    erase_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class EmployeeInvitation(IdMixin, CreatedAtMixin, Base):
    __tablename__ = "employee_invitations"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "employee_id"],
            ["employees.organization_id", "employees.id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["organization_id", "role_id"],
            ["roles.organization_id", "roles.id"],
            ondelete="CASCADE",
        ),
        Index(
            "uq_employee_invitations_one_open",
            "employee_id",
            unique=True,
            postgresql_where=text("accepted_at IS NULL AND revoked_at IS NULL"),
        ),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), index=True
    )
    employee_id: Mapped[uuid.UUID] = mapped_column()
    role_id: Mapped[uuid.UUID] = mapped_column()
    email: Mapped[str] = mapped_column(String(254))
    invited_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    # Empty until the worker creates the token and sends the email.
    token_hash: Mapped[str | None] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
