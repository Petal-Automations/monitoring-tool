import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.billing.models import Feature, Interval


class PriceOut(BaseModel):
    interval: Interval
    # For one employee and one period, in the smallest unit of the currency, such as paise.
    amount: int
    currency: str


class PlanOut(BaseModel):
    key: str
    name: str
    description: str
    features: list[Feature]
    max_seats: int | None
    storage_mb_per_seat: int
    ai_tokens_per_seat: int
    # Without prices, the plan is made individually.
    prices: list[PriceOut]


class ChangeIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    plan: Annotated[str, Field(max_length=40)]
    interval: Interval
    seats: Annotated[int, Field(ge=1, le=100_000)]


class QuoteOut(BaseModel):
    due_now: int
    recurring: int
    currency: str
    interval: Interval
    # When the regular charges begin, if not with the payment.
    starts_at: datetime | None
    # Whether the new plan works right after the payment, or from ``starts_at`` on.
    immediate: bool


class CheckoutOut(BaseModel):
    # The payment page of the provider.
    url: str


class Usage(BaseModel):
    used: int
    # Null without a limit.
    limit: int | None


class NextOut(BaseModel):
    """A checkout that waits for its payment, or a plan that starts later."""

    status: Literal["checkout", "scheduled"]
    plan: str
    plan_name: str
    seats: int
    interval: Interval
    starts_at: datetime | None
    checkout_url: str | None


class SubscriptionOut(BaseModel):
    # Null if this server has no billing. Then nothing is limited.
    provider_name: str | None
    status: Literal["unlimited", "trial", "granted", "active", "past_due", "ended"]
    plan: str | None
    plan_name: str | None
    interval: Interval | None
    # Each month or year, for all seats.
    recurring: int | None
    currency: str | None
    # The end of the trial or of the paid time.
    access_until: datetime | None
    # When recording stops, if nothing more is paid.
    grace_until: datetime | None
    # The subscription ends then, instead of being renewed.
    cancel_at_end: bool
    features: list[Feature]
    seats: Usage
    storage_bytes: Usage
    ai_tokens: Usage
    next: NextOut | None


class InvoiceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    status: str
    amount: int
    currency: str
    issued_at: datetime
    paid_at: datetime | None
    # The invoice at the payment provider.
    url: str | None


class ReceivedOut(BaseModel):
    received: Literal[True] = True
