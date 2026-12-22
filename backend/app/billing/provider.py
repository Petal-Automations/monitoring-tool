"""The border to a payment provider. Everything else in WorkPulse knows only this file.

To add a provider, write a class like ``Razorpay`` and name it in ``PROVIDERS``.
"""

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Protocol

from app.billing.models import Interval
from app.core.config import Settings, get_settings
from app.core.errors import ApiError


class RemoteStatus(StrEnum):
    NEW = "new"  # nobody has paid or authorized anything
    AUTHORIZED = "authorized"  # may charge from the start date on
    ACTIVE = "active"
    FAILING = "failing"  # a charge failed
    ENDED = "ended"


@dataclass(frozen=True)
class RemoteInvoice:
    id: str
    status: str
    amount: int
    currency: str
    issued_at: datetime
    paid_at: datetime | None
    payment_id: str | None
    url: str | None


@dataclass(frozen=True)
class RemoteSubscription:
    id: str
    status: RemoteStatus
    seats: int
    # The end of the period that was charged last, if there was one.
    paid_until: datetime | None
    checkout_url: str | None


@dataclass(frozen=True)
class Event:
    kind: str
    subscription_id: str | None
    event_id: str | None


class PaymentError(Exception):
    """The provider could not be reached or refused. ``code`` is safe to show."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class InvalidSignature(Exception):
    pass


class PaymentProvider(Protocol):
    @property
    def account(self) -> str:
        """Names the provider and the account, for example to keep test and live mode apart."""
        ...

    def create_price(self, name: str, amount: int, currency: str, interval: Interval) -> str: ...

    def create_subscription(
        self,
        price: str,
        interval: Interval,
        seats: int,
        *,
        currency: str,
        reference: str,
        starts_at: datetime | None,
        upfront: int,
        expires_at: datetime,
    ) -> RemoteSubscription: ...

    def fetch(self, subscription_id: str) -> RemoteSubscription: ...

    def invoices(self, subscription_id: str) -> list[RemoteInvoice]: ...

    def cancel(self, subscription_id: str, *, at_period_end: bool) -> None: ...

    def read_event(self, headers: Mapping[str, str], body: bytes) -> Event:
        """Check the signature and read the event, or raise InvalidSignature."""
        ...


def _razorpay(settings: Settings) -> PaymentProvider:
    from app.billing.razorpay import Razorpay

    return Razorpay(settings)


@dataclass(frozen=True)
class Kind:
    title: str
    make: Callable[[Settings], PaymentProvider]


PROVIDERS = {"razorpay": Kind("Razorpay", _razorpay)}


def configured() -> str | None:
    return get_settings().billing_provider


def get_provider() -> PaymentProvider:
    name = configured()
    if name is None:
        raise ApiError(503, "billing_unavailable", "Billing is not set up on this server.")
    return PROVIDERS[name].make(get_settings())
