import uuid
from datetime import date, datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    false,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, CreatedAtMixin, IdMixin, TimestampMixin


class InsightStatus(StrEnum):
    WAITING = "waiting"
    RUNNING = "running"
    READY = "ready"
    FAILED = "failed"


class AiSettings(TimestampMixin, Base):
    """What an organization allows. Without a row, nothing leaves WorkPulse."""

    __tablename__ = "ai_settings"

    organization_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), primary_key=True
    )
    # The provider that the organization agreed to. Another one needs a new decision.
    allowed_provider: Mapped[str | None] = mapped_column(String(40))
    share_usage_names: Mapped[bool] = mapped_column(Boolean, default=False)


class AiUsage(Base):
    """Tokens in each calendar month (UTC). It stays when a summary is deleted."""

    __tablename__ = "ai_usage"
    __table_args__ = (CheckConstraint("input_tokens >= 0 AND output_tokens >= 0", name="tokens"),)

    organization_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), primary_key=True
    )
    month: Mapped[date] = mapped_column(Date, primary_key=True)
    input_tokens: Mapped[int] = mapped_column(BigInteger)
    output_tokens: Mapped[int] = mapped_column(BigInteger)


class AiInsight(IdMixin, CreatedAtMixin, Base):
    """A summary or an answer, together with the numbers that it is based on."""

    __tablename__ = "ai_insights"
    __table_args__ = (
        CheckConstraint("status IN ('waiting', 'running', 'ready', 'failed')", name="status"),
        CheckConstraint(
            "(kind = 'question') = (question IS NOT NULL) AND kind IN ('summary', 'question')",
            name="kind",
        ),
        Index(None, "organization_id", "user_id", "created_at"),
        Index(None, "expires_at"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE")
    )
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(10))
    question: Mapped[str | None] = mapped_column(String(500))
    # What a summary is about: days, team, department and employee.
    filters: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(String(10), default=InsightStatus.WAITING)
    error: Mapped[str | None] = mapped_column(String(40))
    result: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    # Whom and what the person could see. When that shrinks, the result cannot be opened any more.
    scope: Mapped[str | None] = mapped_column(String(64))
    provider: Mapped[str | None] = mapped_column(String(40))
    model: Mapped[str | None] = mapped_column(String(80))
    input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Made by a schedule, so nobody waits in front of the page for it.
    scheduled: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
