import uuid
from datetime import date, datetime
from enum import StrEnum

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
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, CreatedAtMixin, IdMixin, TimestampMixin


class Feature(StrEnum):
    """What a plan can contain. Everything else in WorkPulse belongs to every plan."""

    REPORTS = "reports"
    SCREENSHOTS = "screenshots"
    AI = "ai"


class Interval(StrEnum):
    MONTH = "month"
    YEAR = "year"


class SubscriptionStatus(StrEnum):
    TRIAL = "trial"
    CHECKOUT = "checkout"  # waits for the first payment and gives no access
    SCHEDULED = "scheduled"  # authorized, and starts when the paid time of the old one ends
    ACTIVE = "active"
    GRANTED = "granted"  # agreed individually, and entered by the staff of the platform
    PAST_DUE = "past_due"  # a renewal failed, and the provider tries again
    ENDED = "ended"


class SubscriptionPlan(IdMixin, TimestampMixin, Base):
    """A plan of the platform. The database lets only the staff of the platform change it."""

    __tablename__ = "subscription_plans"

    key: Mapped[str] = mapped_column(String(40), unique=True)
    name: Mapped[str] = mapped_column(String(80))
    description: Mapped[str] = mapped_column(String(300))
    position: Mapped[int] = mapped_column(Integer)
    is_public: Mapped[bool] = mapped_column(Boolean)
    features: Mapped[list[str]] = mapped_column(ARRAY(String(40)))
    max_seats: Mapped[int | None] = mapped_column(Integer)
    storage_mb_per_seat: Mapped[int] = mapped_column(Integer)
    ai_tokens_per_seat: Mapped[int] = mapped_column(Integer)


class PlanPrice(IdMixin, CreatedAtMixin, Base):
    """The price of one seat for one period. A new price is a new row, so old ones stay true."""

    __tablename__ = "plan_prices"
    __table_args__ = (
        CheckConstraint("interval IN ('month', 'year')", name="interval"),
        CheckConstraint("amount >= 100", name="amount"),
        Index(
            "uq_plan_prices_active",
            "plan_id",
            "interval",
            unique=True,
            postgresql_where=text("is_active"),
        ),
    )

    plan_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("subscription_plans.id"))
    interval: Mapped[str] = mapped_column(String(10))
    # In the smallest unit of the currency, such as paise.
    amount: Mapped[int] = mapped_column(BigInteger)
    currency: Mapped[str] = mapped_column(String(3))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class ProviderPrice(CreatedAtMixin, Base):
    """The name of a price at a payment provider. It is made there when it is first needed."""

    __tablename__ = "provider_prices"

    price_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("plan_prices.id"), primary_key=True)
    # The account is part of the name, so that test and live mode never mix.
    provider: Mapped[str] = mapped_column(String(80), primary_key=True)
    external_id: Mapped[str] = mapped_column(String(80))


class Subscription(IdMixin, TimestampMixin, Base):
    """A trial or a paid subscription. An organization can have a current one and a coming one."""

    __tablename__ = "subscriptions"
    __table_args__ = (
        CheckConstraint(
            "status IN ('trial', 'checkout', 'scheduled', 'active', 'granted', "
            "'past_due', 'ended')",
            name="status",
        ),
        CheckConstraint("seats >= 1", name="seats"),
        CheckConstraint("access_until IS NULL OR access_from IS NOT NULL", name="access"),
        UniqueConstraint("provider", "external_id"),
        Index(None, "organization_id", "created_at"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE")
    )
    plan_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("subscription_plans.id"))
    price_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("plan_prices.id"))
    status: Mapped[str] = mapped_column(String(20))
    seats: Mapped[int] = mapped_column(Integer)
    # The time that is paid for. Only what the provider itself confirmed ever changes it.
    access_from: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    access_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # The first regular charge, if it is later than the checkout.
    starts_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Paid at the checkout for the time until then.
    upfront_amount: Mapped[int] = mapped_column(BigInteger, default=0)
    cancel_at_end: Mapped[bool] = mapped_column(Boolean, default=False)
    provider: Mapped[str | None] = mapped_column(String(40))
    external_id: Mapped[str | None] = mapped_column(String(80))
    checkout_url: Mapped[str | None] = mapped_column(String(500))
    synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Invoice(IdMixin, TimestampMixin, Base):
    """A copy of what the payment provider charged, with the ID of the payment."""

    __tablename__ = "invoices"
    __table_args__ = (
        UniqueConstraint("provider", "external_id"),
        Index(None, "organization_id", "issued_at"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE")
    )
    subscription_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("subscriptions.id", ondelete="CASCADE")
    )
    provider: Mapped[str] = mapped_column(String(40))
    external_id: Mapped[str] = mapped_column(String(80))
    status: Mapped[str] = mapped_column(String(20))
    amount: Mapped[int] = mapped_column(BigInteger)
    currency: Mapped[str] = mapped_column(String(3))
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    payment_id: Mapped[str | None] = mapped_column(String(80))
    url: Mapped[str | None] = mapped_column(String(500))


class UsageRecord(Base):
    """The most that an organization used on a day (UTC)."""

    __tablename__ = "usage_records"

    organization_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), primary_key=True
    )
    day: Mapped[date] = mapped_column(Date, primary_key=True)
    employees: Mapped[int] = mapped_column(Integer)
    storage_bytes: Mapped[int] = mapped_column(BigInteger)
    # Calls by people and computers, see api_usage.py.
    api_requests: Mapped[int] = mapped_column(BigInteger, server_default="0")
    # What the plan allowed on that day. Null without a limit.
    seats: Mapped[int | None] = mapped_column(Integer)
    plan_name: Mapped[str | None] = mapped_column(String(80))


class WebhookEvent(IdMixin, Base):
    """A message of the payment provider with a valid signature. Its content is not kept."""

    __tablename__ = "billing_webhook_events"
    __table_args__ = (
        CheckConstraint("status IN ('waiting', 'done', 'ignored')", name="status"),
        # The signature covers the content, so a repeated content is a repeated event.
        UniqueConstraint("provider", "digest"),
        Index(None, "status", "received_at"),
    )

    provider: Mapped[str] = mapped_column(String(40))
    digest: Mapped[str] = mapped_column(String(64))
    event_id: Mapped[str | None] = mapped_column(String(80))
    kind: Mapped[str] = mapped_column(String(80))
    external_subscription_id: Mapped[str | None] = mapped_column(String(80))
    status: Mapped[str] = mapped_column(String(10), default="waiting")
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[str | None] = mapped_column(String(80))
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
