import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    false,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, CreatedAtMixin, IdMixin


class ReportStatus(StrEnum):
    WAITING = "waiting"
    RUNNING = "running"
    READY = "ready"
    FAILED = "failed"


class ReportJob(IdMixin, CreatedAtMixin, Base):
    """A report that someone asked for. The file is in object storage until it expires."""

    __tablename__ = "report_jobs"
    __table_args__ = (
        CheckConstraint("status IN ('waiting', 'running', 'ready', 'failed')", name="status"),
        CheckConstraint("format IN ('csv', 'pdf')", name="format"),
        Index(None, "organization_id", "user_id", "created_at"),
        Index(None, "expires_at"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE")
    )
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(20))
    format: Mapped[str] = mapped_column(String(3))
    # What was asked for: days, team, department and employee.
    filters: Mapped[dict[str, Any]] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(String(10), default=ReportStatus.WAITING)
    error: Mapped[str | None] = mapped_column(String(40))
    # Which employees the person could see. When that changes, the file cannot be opened any more.
    scope: Mapped[str | None] = mapped_column(String(64))
    storage_key: Mapped[str | None] = mapped_column(String(200))
    size_bytes: Mapped[int | None] = mapped_column(Integer)
    row_count: Mapped[int | None] = mapped_column(Integer)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Made by a schedule, so nobody waits in front of the page for it.
    scheduled: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class ReportSchedule(IdMixin, CreatedAtMixin, Base):
    """A report, or an AI summary, that is made again and again for one person."""

    __tablename__ = "report_schedules"
    __table_args__ = (
        CheckConstraint("period IN ('day', 'week', 'month')", name="period"),
        CheckConstraint("(kind = 'ai_summary') = (format IS NULL)", name="format"),
        *(
            ForeignKeyConstraint(
                ["organization_id", column],
                [f"{table}.organization_id", f"{table}.id"],
                ondelete="CASCADE",
            )
            for column, table in (("team_id", "teams"), ("department_id", "departments"))
        ),
        Index(None, "organization_id", "next_run_at"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE")
    )
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(20))
    format: Mapped[str | None] = mapped_column(String(3))
    # The day, week or month before the run.
    period: Mapped[str] = mapped_column(String(5))
    team_id: Mapped[uuid.UUID | None] = mapped_column()
    department_id: Mapped[uuid.UUID | None] = mapped_column()
    next_run_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Why the last run made nothing.
    last_error: Mapped[str | None] = mapped_column(String(40))
