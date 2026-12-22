import uuid
from datetime import date, datetime
from typing import Annotated, Any, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints

from app.billing.models import Feature, Interval
from app.billing.schemas import InvoiceOut
from app.core.schemas import Patch

Reason = Annotated[str, StringConstraints(strip_whitespace=True, min_length=5, max_length=500)]
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=80)]
Seats = Annotated[int, Field(ge=1, le=100_000)]


class _In(BaseModel):
    model_config = ConfigDict(extra="forbid")


class _Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class PlanState(BaseModel):
    """What gives an organization its access now."""

    status: Literal["unlimited", "trial", "granted", "active", "past_due", "ended"]
    plan_name: str | None
    seats: int | None
    access_until: datetime | None


class AdminOrganization(BaseModel):
    id: uuid.UUID
    name: str
    status: Literal["active", "suspended"]
    created_at: datetime
    members: int
    employees: int
    devices: int
    last_contact: datetime | None
    storage_bytes: int
    plan: PlanState


class Contact(BaseModel):
    full_name: str
    email: str


class SubscriptionRow(_Out):
    id: uuid.UUID
    plan_name: str
    status: str
    seats: int
    access_from: datetime | None
    access_until: datetime | None
    created_at: datetime


class UsageDay(_Out):
    day: date
    employees: int
    storage_bytes: int
    # Calls by the people and the computers of the organization.
    api_requests: int
    seats: int | None


class SupportOut(BaseModel):
    id: uuid.UUID
    organization_id: uuid.UUID
    requested_by: str
    reason: str
    hours: int
    status: Literal["waiting", "open", "ended"]
    created_at: datetime
    expires_at: datetime | None


class AdminOrganizationDetail(AdminOrganization):
    owners: list[Contact]
    subscriptions: list[SubscriptionRow]
    invoices: list[InvoiceOut]
    # The last 31 days, oldest first.
    usage: list[UsageDay]
    support: list[SupportOut]


class StatusIn(_In):
    status: Literal["active", "suspended"]
    reason: Reason


class ReasonIn(_In):
    reason: Reason


class GrantIn(_In):
    plan: Annotated[str, Field(max_length=40)]
    seats: Seats
    until: AwareDatetime
    reason: Reason


class SupportIn(_In):
    reason: Reason
    hours: Annotated[int, Field(ge=1, le=72)]


class AdminPrice(_Out):
    id: uuid.UUID
    interval: Interval
    amount: int
    currency: str
    is_active: bool
    created_at: datetime


class AdminPlan(BaseModel):
    key: str
    name: str
    description: str
    position: int
    is_public: bool
    features: list[Feature]
    max_seats: int | None
    storage_mb_per_seat: int
    ai_tokens_per_seat: int
    prices: list[AdminPrice]


class PlanIn(_In):
    key: Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]{1,39}$")]
    name: Text
    description: Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)] = ""
    position: Annotated[int, Field(ge=0, le=1000)] = 100
    # Only public plans are on the price list. Others can be given to single organizations.
    is_public: bool = False
    features: set[Feature]
    max_seats: Seats | None = None
    storage_mb_per_seat: Annotated[int, Field(ge=0, le=1_000_000)]
    ai_tokens_per_seat: Annotated[int, Field(ge=0, le=10_000_000)]


class PlanPatch(Patch):
    clearable = frozenset({"max_seats"})

    name: Text | None = None
    description: Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)] | None = (
        None
    )
    position: Annotated[int, Field(ge=0, le=1000)] | None = None
    is_public: bool | None = None
    features: set[Feature] | None = None
    max_seats: Seats | None = None
    storage_mb_per_seat: Annotated[int, Field(ge=0, le=1_000_000)] | None = None
    ai_tokens_per_seat: Annotated[int, Field(ge=0, le=10_000_000)] | None = None


class PriceIn(_In):
    interval: Interval
    # Null takes the price off the list.
    amount: Annotated[int, Field(ge=100, le=100_000_000)] | None
    currency: Annotated[str, StringConstraints(pattern=r"^[A-Z]{3}$")] = "INR"


class AdminUser(BaseModel):
    id: uuid.UUID
    full_name: str
    email: str
    created_at: datetime
    last_login_at: datetime | None
    email_verified: bool
    disabled: bool
    is_platform_admin: bool


class UserIn(_In):
    disabled: bool
    reason: Reason


class ActionOut(BaseModel):
    id: uuid.UUID
    actor_name: str | None
    action: str
    organization_id: uuid.UUID | None
    target_type: str | None
    target_id: str | None
    reason: str | None
    details: dict[str, Any]
    ip_address: str | None
    created_at: datetime


class Totals(_Out):
    organizations: int
    suspended: int
    # In the last 30 days.
    new_organizations: int
    users: int
    employees: int
    devices: int
    connected: int
    storage_bytes: int


class Income(BaseModel):
    """What the paid subscriptions bring in a month, with a yearly price divided by twelve."""

    currency: str
    amount: int


class Overview(BaseModel):
    totals: Totals
    # Organizations by the state of their plan.
    plans: dict[str, int]
    monthly_income: list[Income]


class Part(BaseModel):
    name: Literal["database", "redis", "storage"]
    status: Literal["ok", "unavailable", "not_set_up"]
    milliseconds: float | None


class Queue(BaseModel):
    name: str
    waiting: int


class Job(BaseModel):
    name: str
    every_seconds: int
    status: Literal["ok", "late", "failed", "never"]
    started_at: datetime | None
    succeeded_at: datetime | None
    error: str | None


class Health(BaseModel):
    release: str
    environment: str
    parts: list[Part]
    queues: list[Queue]
    jobs: list[Job]
    waiting_emails: int
    failed_emails: int
    waiting_payments: int
    ai_provider: str | None
    billing_provider: str | None
    trial_days: int
