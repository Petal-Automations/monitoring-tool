import uuid
from datetime import date
from enum import StrEnum

from sqlalchemy import (
    CheckConstraint,
    Date,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, IdMixin, TimestampMixin


class Rating(StrEnum):
    """What an organization thinks of a category. WorkPulse does not decide this."""

    WORK = "work"
    NEUTRAL = "neutral"
    OTHER = "other"


KIND = "kind IN ('application', 'website')"


class UsageCategory(IdMixin, TimestampMixin, Base):
    __tablename__ = "usage_categories"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        UniqueConstraint("organization_id", "name"),
        CheckConstraint("rating IN ('work', 'neutral', 'other')", name="rating"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE")
    )
    name: Mapped[str] = mapped_column(String(60))
    rating: Mapped[str] = mapped_column(String(10))


class CategoryRule(IdMixin, TimestampMixin, Base):
    """Puts one program, or one domain with its subdomains, into a category."""

    __tablename__ = "category_rules"
    __table_args__ = (
        UniqueConstraint("organization_id", "kind", "name"),
        ForeignKeyConstraint(
            ["organization_id", "category_id"],
            ["usage_categories.organization_id", "usage_categories.id"],
            ondelete="CASCADE",
        ),
        CheckConstraint(KIND, name="kind"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE")
    )
    category_id: Mapped[uuid.UUID] = mapped_column(index=True)
    kind: Mapped[str] = mapped_column(String(12))
    # In lower case, because Windows and the web do not tell upper and lower case apart.
    name: Mapped[str] = mapped_column(String(253))


class DailyUsage(Base):
    """How long one program or website was in front on one working day.

    It is calculated from the spans, and calculated again whenever new ones arrive.
    """

    __tablename__ = "daily_usage"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "employee_id"],
            ["employees.organization_id", "employees.id"],
            ondelete="CASCADE",
        ),
        CheckConstraint(KIND, name="kind"),
        CheckConstraint("seconds >= 0 AND browsing_seconds BETWEEN 0 AND seconds", name="seconds"),
        Index(None, "organization_id", "day"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE")
    )
    employee_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    day: Mapped[date] = mapped_column(Date, primary_key=True)
    kind: Mapped[str] = mapped_column(String(12), primary_key=True)
    name: Mapped[str] = mapped_column(String(253), primary_key=True)
    seconds: Mapped[int] = mapped_column(Integer)
    # The part of a program's time in which a website was recorded as well. That time counts for the
    # website and not for the browser, so nothing counts twice in the categories.
    browsing_seconds: Mapped[int] = mapped_column(Integer, default=0)
