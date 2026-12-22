"""Stands in for Razorpay Subscriptions in tests. It moves no money.

``StandIn`` follows the documented rules of the API as far as WorkPulse depends on them. Run as a
program, it also has a payment page and sends signed webhooks, for the browser tests.
"""

import base64
import hashlib
import hmac
import itertools
import json
import os
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, urlsplit

DAY = 86400
LENGTH = {"monthly": 30 * DAY, "yearly": 365 * DAY}


class Refused(Exception):
    pass


class StandIn:
    def __init__(self, key: str, secret: str, page: str = "https://pay.example") -> None:
        self._auth = "Basic " + base64.b64encode(f"{key}:{secret}".encode()).decode()
        self._page = page
        self._ids = itertools.count(1)
        self.offset = 0
        self.plans: dict[str, dict[str, Any]] = {}
        self.subscriptions: dict[str, dict[str, Any]] = {}
        self.invoices: list[dict[str, Any]] = []
        self.requests: list[tuple[str, str, dict[str, Any]]] = []

    def now(self) -> int:
        return int(time.time()) + self.offset

    def _id(self, kind: str) -> str:
        return f"{kind}_{next(self._ids):014d}"

    # The API

    def handle(
        self, method: str, url: str, authorization: str | None, body: dict[str, Any]
    ) -> tuple[int, dict[str, Any]]:
        if authorization != self._auth:
            return 401, {"error": {"description": "The api key provided is invalid"}}
        path, query = urlsplit(url).path, parse_qs(urlsplit(url).query)
        self.requests.append((method, path, body))
        try:
            return 200, self._answer(method, path.removeprefix("/v1/").split("/"), query, body)
        except Refused as error:
            return 400, {"error": {"code": "BAD_REQUEST_ERROR", "description": str(error)}}

    def _answer(
        self, method: str, path: list[str], query: dict[str, list[str]], body: dict[str, Any]
    ) -> dict[str, Any]:
        match method, path:
            case "POST", ["plans"]:
                plan = {"id": self._id("plan"), **body}
                self.plans[plan["id"]] = plan
                return plan
            case "POST", ["subscriptions"]:
                return self._create(body)
            case "GET", ["subscriptions", key]:
                return self._find(key)
            case "POST", ["subscriptions", key, "cancel"]:
                return self._cancel(self._find(key), body["cancel_at_cycle_end"])
            case "GET", ["invoices"]:
                wanted = query["subscription_id"][0]
                items = [i for i in self.invoices if i["subscription_id"] == wanted]
                return {"entity": "collection", "count": len(items), "items": items}
        raise Refused("The requested URL was not found on the server.")

    def _find(self, key: str) -> dict[str, Any]:
        if key not in self.subscriptions:
            raise Refused("The id provided does not exist")
        return self.subscriptions[key]

    def _create(self, body: dict[str, Any]) -> dict[str, Any]:
        if body["plan_id"] not in self.plans:
            raise Refused("The id provided does not exist")
        if body.get("start_at", self.now() + 1) <= self.now():
            raise Refused("The start time must be in the future")
        key = self._id("sub")
        self.subscriptions[key] = {
            "id": key,
            "entity": "subscription",
            "plan_id": body["plan_id"],
            "status": "created",
            "current_start": None,
            "current_end": None,
            "quantity": body["quantity"],
            "paid_count": 0,
            "total_count": body["total_count"],
            "start_at": body.get("start_at"),
            "notes": body["notes"],
            "short_url": f"{self._page}/pay/{key}",
            "addons": body.get("addons", []),
            "cancel_at_cycle_end": False,
        }
        return self.subscriptions[key]

    def _cancel(self, found: dict[str, Any], at_end: bool) -> dict[str, Any]:
        if found["status"] in ("cancelled", "completed", "expired"):
            raise Refused(f"Subscription is not cancellable in {found['status']} status.")
        if at_end and not found["current_end"]:
            raise Refused("Subscription cannot be cancelled since no billing cycle is going on")
        if at_end:
            found["cancel_at_cycle_end"] = True
        else:
            found["status"] = "cancelled"
        return found

    # What customers and time do

    def _invoice(self, found: dict[str, Any], amount: int) -> None:
        self.invoices.append(
            {
                "id": self._id("inv"),
                "subscription_id": found["id"],
                "status": "paid",
                "amount": amount,
                "currency": self.plans[found["plan_id"]]["item"]["currency"],
                "issued_at": self.now(),
                "paid_at": self.now(),
                "payment_id": self._id("pay"),
                "short_url": f"{self._page}/invoice",
            }
        )

    def pay(self, key: str) -> None:
        """A customer completes the payment page."""
        found = self.subscriptions[key]
        if found["status"] != "created":
            raise Refused("This page was already used")
        if found["start_at"]:
            found["status"] = "authenticated"
            if found["addons"]:
                self._invoice(found, sum(a["item"]["amount"] for a in found["addons"]))
        else:
            self.charge(key)

    def charge(self, key: str) -> None:
        """The next regular charge succeeds, or the subscription ends as it was asked to."""
        found = self.subscriptions[key]
        if found["cancel_at_cycle_end"]:
            found["status"] = "cancelled"
            return
        plan = self.plans[found["plan_id"]]
        start = found["current_end"] or found["start_at"] or self.now()
        found.update(
            status="active",
            current_start=start,
            current_end=start + LENGTH[plan["period"]],
            paid_count=found["paid_count"] + 1,
        )
        self._invoice(found, plan["item"]["amount"] * found["quantity"])

    def event(self, kind: str, key: str, number: int = 1) -> bytes:
        payload = {"subscription": {"entity": self.subscriptions[key]}}
        message = {"event": kind, "payload": payload, "created_at": self.now(), "number": number}
        return json.dumps(message).encode()


def sign(body: bytes, secret: str) -> str:
    return hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def main() -> None:
    webhook, secret = os.environ["WEBHOOK_URL"], os.environ["WP_BILLING_WEBHOOK_SECRET"]
    stand_in = StandIn(
        os.environ["WP_BILLING_KEY_ID"],
        os.environ["WP_BILLING_KEY_SECRET"],
        os.environ["PAGE_URL"],
    )

    class Handler(BaseHTTPRequestHandler):
        def _send(self, status: int, kind: str, content: bytes) -> None:
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            self.wfile.write(content)

        def _page(self, text: str) -> None:
            self._send(200, "text/html", f"<!doctype html><title>Test</title>{text}".encode())

        def do_GET(self) -> None:
            if self.path.startswith("/pay/"):
                self._page("<form method=post><button>Pay with test money</button></form>")
            else:
                self._api("GET")

        def do_POST(self) -> None:
            if not self.path.startswith("/pay/"):
                return self._api("POST")
            key = self.path.removeprefix("/pay/")
            stand_in.pay(key)
            body = stand_in.event("subscription.activated", key)
            request = urllib.request.Request(  # noqa: S310
                webhook,
                body,
                {"X-Razorpay-Signature": sign(body, secret), "X-Razorpay-Event-Id": f"ev_{key}"},
            )
            with urllib.request.urlopen(request, timeout=10):  # noqa: S310
                self._page("<h1>Paid with test money</h1>")

        def _api(self, method: str) -> None:
            length = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(length)) if length else {}
            status, answer = stand_in.handle(
                method, self.path, self.headers.get("Authorization"), body
            )
            self._send(status, "application/json", json.dumps(answer).encode())

    ThreadingHTTPServer(("0.0.0.0", 8901), Handler).serve_forever()  # noqa: S104


if __name__ == "__main__":
    main()
