"""Razorpay Subscriptions, https://razorpay.com/docs/api/payments/subscriptions

Its page takes the payment, so no card data ever reaches WorkPulse.
"""

import hashlib
import hmac
import json
from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any

import httpx2

from app.billing.models import Interval
from app.billing.provider import (
    Event,
    InvalidSignature,
    PaymentError,
    RemoteInvoice,
    RemoteStatus,
    RemoteSubscription,
)
from app.core.config import Settings
from app.core.logging import get_logger

log = get_logger(__name__)

API = "https://api.razorpay.com"
TIMEOUT = httpx2.Timeout(10)
PERIODS = {Interval.MONTH: "monthly", Interval.YEAR: "yearly"}
# Razorpay needs an end. Ten years are far enough away, and a new checkout starts again.
CYCLES = {Interval.MONTH: 120, Interval.YEAR: 10}
STATUS = {
    "created": RemoteStatus.NEW,
    "authenticated": RemoteStatus.AUTHORIZED,
    "active": RemoteStatus.ACTIVE,
    "pending": RemoteStatus.FAILING,
    "halted": RemoteStatus.FAILING,
    "paused": RemoteStatus.FAILING,
    "cancelled": RemoteStatus.ENDED,
    "completed": RemoteStatus.ENDED,
    "expired": RemoteStatus.ENDED,
}


def _time(value: int | None) -> datetime | None:
    return datetime.fromtimestamp(value, UTC) if value else None


class Razorpay:
    def __init__(self, settings: Settings, transport: httpx2.BaseTransport | None = None) -> None:
        if not (settings.billing_key_id and settings.billing_key_secret):
            raise RuntimeError("Razorpay needs WP_BILLING_KEY_ID and WP_BILLING_KEY_SECRET")
        self._secret = settings.billing_webhook_secret
        self._auth = (settings.billing_key_id, settings.billing_key_secret.get_secret_value())
        self._base = f"{(settings.billing_base_url or API).rstrip('/')}/v1"
        self._transport = transport

    @property
    def account(self) -> str:
        return f"razorpay:{self._auth[0]}"

    def _call(self, method: str, path: str, **kwargs: Any) -> dict[str, Any]:
        try:
            with httpx2.Client(
                auth=self._auth, timeout=TIMEOUT, transport=self._transport
            ) as client:
                response = client.request(method, f"{self._base}{path}", **kwargs)
        except httpx2.HTTPError as error:
            log.warning("payment_provider_unreachable", error=type(error).__name__)
            raise PaymentError("provider_busy") from error
        if response.is_success:
            found: dict[str, Any] = response.json()
            return found
        # The description explains the request and has no personal data in it.
        reason = _description(response)
        log.warning("payment_provider_refused", status=response.status_code, reason=reason)
        if response.status_code in (401, 403):
            raise PaymentError("provider_setup")
        busy = response.status_code == 429 or response.status_code >= 500
        raise PaymentError("provider_busy" if busy else "provider_refused")

    def create_price(self, name: str, amount: int, currency: str, interval: Interval) -> str:
        item = {"name": name, "amount": amount, "currency": currency}
        body = {"period": PERIODS[interval], "interval": 1, "item": item}
        return str(self._call("POST", "/plans", json=body)["id"])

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
    ) -> RemoteSubscription:
        body: dict[str, Any] = {
            "plan_id": price,
            "total_count": CYCLES[interval],
            "quantity": seats,
            "expire_by": int(expires_at.timestamp()),
            "customer_notify": True,
            "notes": {"workpulse_subscription": reference},
        }
        if starts_at:
            body["start_at"] = int(starts_at.timestamp())
        if upfront:
            item = {"name": "Change of plan", "amount": upfront, "currency": currency}
            body["addons"] = [{"item": item}]
        return self._subscription(self._call("POST", "/subscriptions", json=body))

    def fetch(self, subscription_id: str) -> RemoteSubscription:
        return self._subscription(self._call("GET", f"/subscriptions/{subscription_id}"))

    def _subscription(self, data: dict[str, Any]) -> RemoteSubscription:
        status = STATUS.get(data["status"])
        if status is None:
            raise PaymentError("unknown_status")
        # "Active" without a charged period would be access without a payment.
        if status == RemoteStatus.ACTIVE and not data.get("paid_count"):
            status = RemoteStatus.AUTHORIZED
        return RemoteSubscription(
            id=data["id"],
            status=status,
            seats=data["quantity"],
            paid_until=_time(data.get("current_end")) if status == RemoteStatus.ACTIVE else None,
            checkout_url=data.get("short_url"),
        )

    def invoices(self, subscription_id: str) -> list[RemoteInvoice]:
        found = self._call("GET", "/invoices", params={"subscription_id": subscription_id})
        return [
            RemoteInvoice(
                id=item["id"],
                status=item["status"],
                amount=item["amount"],
                currency=item["currency"],
                issued_at=_time(item.get("issued_at")) or datetime.now(UTC),
                paid_at=_time(item.get("paid_at")),
                payment_id=item.get("payment_id"),
                url=item.get("short_url"),
            )
            for item in found["items"]
            # A list that ignored the filter would mix the invoices of customers.
            if item.get("subscription_id") == subscription_id
        ]

    def cancel(self, subscription_id: str, *, at_period_end: bool) -> None:
        body = {"cancel_at_cycle_end": at_period_end}
        self._call("POST", f"/subscriptions/{subscription_id}/cancel", json=body)

    def read_event(self, headers: Mapping[str, str], body: bytes) -> Event:
        if self._secret is None:
            raise InvalidSignature
        expected = hmac.new(self._secret.get_secret_value().encode(), body, hashlib.sha256)
        given = headers.get("x-razorpay-signature", "")
        if not hmac.compare_digest(expected.hexdigest().encode(), given.encode()):
            raise InvalidSignature
        data = json.loads(body)
        subscription = data.get("payload", {}).get("subscription", {}).get("entity", {})
        event_id = headers.get("x-razorpay-event-id")
        return Event(
            kind=str(data["event"])[:80],
            subscription_id=subscription.get("id"),
            event_id=event_id[:80] if event_id else None,
        )


def _description(response: httpx2.Response) -> str:
    try:
        return str(response.json()["error"]["description"])[:200]
    except (ValueError, KeyError, TypeError):
        return "unreadable"
