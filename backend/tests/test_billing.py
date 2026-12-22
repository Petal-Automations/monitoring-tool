import json
import threading
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx2
import pytest
from kombu.exceptions import OperationalError
from payment_stand_in import DAY, StandIn, sign
from pydantic import SecretStr
from redis import Redis
from sqlalchemy import Engine, text

from app.billing import provider
from app.billing.razorpay import Razorpay
from app.billing.tasks import reconcile, record_usage
from app.core.config import Settings, get_settings
from app.core.storage import get_storage
from app.worker.celery_app import celery_app
from tests.conftest import Account
from tests.test_ai import Stand, stand, turn_on  # noqa: F401
from tests.test_devices import link
from tests.test_employees import MakeAccount, MakeClient, Org, org  # noqa: F401
from tests.test_monitoring import allow_everything, send, span
from tests.test_reports import ask, rows
from tests.test_screenshots import describe, picture
from tests.test_tenancy import AddMember

SECRET = "webhook-secret-for-tests"
KEY = ("rzp_test_key", "key-secret-for-tests")


class Shop:
    """The stand-in, with what a test wants to go wrong."""

    def __init__(self) -> None:
        self.api = StandIn(*KEY)
        self.broken: Callable[[httpx2.Request], httpx2.Response | None] = lambda _: None

    def handle(self, request: httpx2.Request) -> httpx2.Response:
        if (wrong := self.broken(request)) is not None:
            return wrong
        body = json.loads(request.content) if request.content else {}
        status, answer = self.api.handle(
            request.method, str(request.url), request.headers.get("Authorization"), body
        )
        return httpx2.Response(status, json=answer)

    @property
    def last(self) -> str:
        return list(self.api.subscriptions)[-1]


@pytest.fixture
def shop(monkeypatch: pytest.MonkeyPatch) -> Shop:
    shop, settings = Shop(), get_settings()
    monkeypatch.setattr(settings, "billing_provider", "razorpay")
    monkeypatch.setattr(settings, "billing_key_id", KEY[0])
    monkeypatch.setattr(settings, "billing_key_secret", SecretStr(KEY[1]))
    monkeypatch.setattr(settings, "billing_webhook_secret", SecretStr(SECRET))

    def make(settings: Settings) -> Razorpay:
        return Razorpay(settings, httpx2.MockTransport(shop.handle))

    monkeypatch.setitem(provider.PROVIDERS, "razorpay", provider.Kind("Stand-in", make))
    return shop


def deliver(account: Account, body: bytes, signature: str | bytes | None = None) -> Any:
    """A webhook. It has no session and no organization, like the real one."""
    headers = {"X-Razorpay-Signature": sign(body, SECRET) if signature is None else signature}
    return account.client.post("/api/v1/billing/webhooks/razorpay", content=body, headers=headers)


def tell(account: Account, shop: Shop, kind: str, key: str | None = None) -> None:
    assert deliver(account, shop.api.event(kind, key or shop.last)).status_code == 200


def change(plan: str = "professional", seats: int = 10, interval: str = "month") -> dict[str, Any]:
    return {"plan": plan, "seats": seats, "interval": interval}


def checkout(account: Account, **wanted: Any) -> None:
    started = account.call("POST", "/billing/checkout", json=change(**wanted))
    assert started.status_code == 200, started.text


def buy(account: Account, shop: Shop, **wanted: Any) -> str:
    checkout(account, **wanted)
    shop.api.pay(shop.last)
    tell(account, shop, "subscription.activated")
    return shop.last


def now_has(account: Account) -> dict[str, Any]:
    found: dict[str, Any] = account.call("GET", "/billing/subscription").json()
    return found


def pass_time(engine: Engine, shop: Shop, days: int) -> None:
    """Move everything that is stored into the past, which is the same as waiting."""
    with engine.begin() as conn:
        for column in ("access_from", "access_until", "starts_at", "synced_at", "created_at"):
            conn.execute(
                text(f"UPDATE subscriptions SET {column} = {column} - make_interval(days => :d)"),
                {"d": days},
            )
    for found in shop.api.subscriptions.values():
        for field in ("current_start", "current_end", "start_at"):
            if found[field]:
                found[field] -= days * DAY


def in_days(moment: str) -> int:
    return round((datetime.fromisoformat(moment) - datetime.now(UTC)) / timedelta(days=1))


def add_people(account: Account, count: int, start: int = 0) -> list[int]:
    return [
        account.call(
            "POST",
            "/employees",
            json={"full_name": f"Person {i}", "work_email": f"p{i}@example.com"},
        ).status_code
        for i in range(start, start + count)
    ]


# The price list and the trial


def test_the_price_list_is_public_and_only_readable(
    make_account: MakeAccount, app_engine: Engine
) -> None:
    account = make_account()
    plans = account.client.get("/api/v1/billing/plans").json()
    assert [p["key"] for p in plans] == ["basic", "professional", "business", "enterprise"]
    monthly = {
        p["key"]: next((x["amount"] for x in p["prices"] if x["interval"] == "month"), None)
        for p in plans
    }
    assert monthly == {
        "basic": 14900,
        "professional": 29900,
        "business": 44900,
        "enterprise": None,
    }
    with app_engine.connect() as conn, pytest.raises(Exception, match="permission denied"):
        conn.execute(text("UPDATE plan_prices SET amount = 100"))


def test_without_a_provider_nothing_is_limited(make_account: MakeAccount) -> None:
    account = make_account()
    found = now_has(account)
    assert (found["status"], found["seats"]["limit"]) == ("unlimited", None)
    assert found["features"] == ["ai", "reports", "screenshots"]
    refused = account.call("POST", "/billing/checkout", json=change())
    assert (refused.status_code, refused.json()["error"]["code"]) == (503, "billing_unavailable")
    assert deliver(account, b"{}").status_code == 404


def test_a_trial_ends_by_itself(
    make_account: MakeAccount, shop: Shop, owner_engine: Engine
) -> None:
    account = make_account()
    found = now_has(account)
    assert (found["status"], found["plan"], found["seats"]) == (
        "trial",
        "business",
        {"used": 0, "limit": 25},
    )
    assert in_days(found["access_until"]) == 14
    assert add_people(account, 1) == [201]
    pass_time(owner_engine, shop, 14)
    found = now_has(account)
    assert (found["status"], found["features"]) == ("ended", [])
    refused = account.call(
        "POST", "/employees", json={"full_name": "Late", "work_email": "late@example.com"}
    )
    assert (refused.status_code, refused.json()["error"]["code"]) == (403, "subscription_ended")
    # Everything that exists stays readable.
    assert account.call("GET", "/employees").json()["total"] == 1


# Payments


def test_only_a_confirmed_payment_opens_a_plan(make_account: MakeAccount, shop: Shop) -> None:
    account = make_account()
    quote = account.call("POST", "/billing/quote", json=change()).json()
    assert quote == {
        "due_now": 299000,
        "recurring": 299000,
        "currency": "INR",
        "interval": "month",
        "starts_at": None,
        "immediate": True,
    }
    checkout(account)
    found = now_has(account)
    assert (found["status"], found["next"]["status"]) == ("trial", "checkout")
    # A real signature on an untrue claim changes nothing, because the provider is asked.
    claim = json.loads(shop.api.event("subscription.activated", shop.last))
    claim["payload"]["subscription"]["entity"].update(status="active", paid_count=1)
    assert deliver(account, json.dumps(claim).encode()).status_code == 200
    assert now_has(account)["status"] == "trial"

    shop.api.pay(shop.last)
    assert now_has(account)["status"] == "trial"
    tell(account, shop, "subscription.activated")
    found = now_has(account)
    assert (found["status"], found["plan"], found["next"]) == ("active", "professional", None)
    assert (found["recurring"], found["seats"]["limit"]) == (299000, 10)
    assert found["features"] == ["reports", "screenshots"]
    assert (in_days(found["access_until"]), in_days(found["grace_until"])) == (30, 37)
    (invoice,) = account.call("GET", "/billing/invoices").json()
    assert (invoice["amount"], invoice["status"], invoice["currency"]) == (299000, "paid", "INR")
    actions = [e["action"] for e in account.call("GET", "/audit-logs").json()["items"]]
    assert {"billing.checkout_started", "billing.subscription_changed"} <= set(actions)


def test_a_webhook_needs_a_true_signature(
    make_account: MakeAccount, shop: Shop, owner_engine: Engine
) -> None:
    account = make_account()
    checkout(account)
    shop.api.pay(shop.last)
    body = shop.api.event("subscription.activated", shop.last)
    for wrong in ("", "0" * 64, sign(body, "other"), sign(body + b" ", SECRET), b"\xc3\xa9"):
        refused = deliver(account, body, wrong)
        assert (refused.status_code, refused.json()["error"]["code"]) == (400, "invalid_signature")
    assert deliver(account, b"x" * 300_000).status_code == 413
    with owner_engine.connect() as conn:
        assert conn.scalar(text("SELECT count(*) FROM billing_webhook_events")) == 0
    assert now_has(account)["status"] == "trial"


def test_repeated_and_old_webhooks_do_nothing(
    make_account: MakeAccount, shop: Shop, owner_engine: Engine
) -> None:
    account = make_account()
    checkout(account)
    key = shop.last
    shop.api.pay(key)
    body = shop.api.event("subscription.activated", key)
    deliver(account, body)
    before, calls = now_has(account), len(shop.api.requests)
    for _ in range(3):
        assert deliver(account, body).status_code == 200
    assert len(shop.api.requests) == calls
    assert now_has(account) == before
    with owner_engine.connect() as conn:
        events = conn.execute(text("SELECT status, attempts FROM billing_webhook_events")).all()
    assert [tuple(e) for e in events] == [("done", 1)]
    # After the end, an old message that was never delivered does not open the plan again.
    shop.api.subscriptions[key]["status"] = "cancelled"
    tell(account, shop, "subscription.cancelled")
    pass_time(owner_engine, shop, 31)
    late = json.loads(body)
    late["number"] = 2
    deliver(account, json.dumps(late).encode())
    assert now_has(account)["status"] == "ended"


def test_unknown_subscriptions_are_ignored(
    make_account: MakeAccount, shop: Shop, owner_engine: Engine
) -> None:
    account = make_account()
    body = json.dumps(
        {"event": "subscription.charged", "payload": {"subscription": {"entity": {"id": "sub_x"}}}}
    ).encode()
    assert deliver(account, body).status_code == 200
    assert deliver(account, b'{"event": "payment.captured", "payload": {}}').status_code == 200
    with owner_engine.connect() as conn:
        states = conn.scalars(text("SELECT status FROM billing_webhook_events")).all()
    assert states == ["ignored", "ignored"]


def test_lost_and_failed_webhooks_are_made_up_for(
    make_account: MakeAccount,
    shop: Shop,
    owner_engine: Engine,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    lost, failed, unqueued = make_account(), make_account(), make_account()
    checkout(lost)
    shop.api.pay(shop.last)

    checkout(failed)
    shop.api.pay(shop.last)
    shop.broken = lambda _: httpx2.Response(500, json={})
    tell(failed, shop, "subscription.activated")
    shop.broken = lambda _: None

    checkout(unqueued)
    shop.api.pay(shop.last)

    def no_queue(*_: Any, **__: Any) -> None:
        raise OperationalError("down")

    with monkeypatch.context() as patch:
        patch.setattr(celery_app, "send_task", no_queue)
        tell(unqueued, shop, "subscription.activated")
    assert {now_has(a)["status"] for a in (lost, failed, unqueued)} == {"trial"}
    with owner_engine.begin() as conn:
        waiting = conn.execute(
            text("SELECT status, error FROM billing_webhook_events ORDER BY received_at")
        ).all()
        conn.execute(
            text("UPDATE billing_webhook_events SET received_at = received_at - interval '5 min'")
        )
    assert [tuple(w) for w in waiting] == [("waiting", "provider_busy"), ("waiting", None)]
    reconcile()
    assert {now_has(a)["status"] for a in (lost, failed, unqueued)} == {"active"}
    calls = len(shop.api.requests)
    reconcile()
    assert len(shop.api.requests) == calls


def test_a_renewal_that_fails_has_days_of_grace(
    make_account: MakeAccount, shop: Shop, owner_engine: Engine
) -> None:
    account = make_account()
    key = buy(account, shop)
    pass_time(owner_engine, shop, 30)
    # Without any news, a paid subscription goes on for a week.
    assert now_has(account)["status"] == "active"
    shop.api.subscriptions[key]["status"] = "pending"
    tell(account, shop, "subscription.pending")
    found = now_has(account)
    assert (found["status"], in_days(found["grace_until"])) == ("past_due", 7)
    assert add_people(account, 1) == [201]
    pass_time(owner_engine, shop, 7)
    assert now_has(account)["status"] == "ended"
    # The provider's later try succeeds.
    shop.api.charge(key)
    tell(account, shop, "subscription.charged")
    assert now_has(account)["status"] == "active"
    assert len(account.call("GET", "/billing/invoices").json()) == 2


# Changes


def test_a_better_plan_starts_at_once_for_the_difference(
    make_account: MakeAccount, shop: Shop, owner_engine: Engine
) -> None:
    account = make_account()
    old = buy(account, shop, plan="basic")
    pass_time(owner_engine, shop, 15)
    quote = account.call("POST", "/billing/quote", json=change("business", 10)).json()
    # Half a month is left: about half of 10 times 449 minus 149 rupees.
    assert quote["due_now"] == pytest.approx(300_000 / 2, rel=0.03)
    assert (quote["recurring"], quote["immediate"], in_days(quote["starts_at"])) == (
        449000,
        True,
        15,
    )
    new = buy(account, shop, plan="business")
    found = now_has(account)
    assert (found["plan"], found["status"], in_days(found["access_until"])) == (
        "business",
        "active",
        15,
    )
    assert shop.api.subscriptions[old]["status"] == "cancelled"
    paid = sorted(i["amount"] for i in account.call("GET", "/billing/invoices").json())
    assert paid == [pytest.approx(quote["due_now"], rel=0.001), 149000]
    pass_time(owner_engine, shop, 15)
    shop.api.charge(new)
    tell(account, shop, "subscription.charged")
    found = now_has(account)
    assert (found["plan"], in_days(found["access_until"])) == ("business", 30)


def test_a_change_that_is_authorized_but_not_paid_waits(
    make_account: MakeAccount, shop: Shop
) -> None:
    account = make_account()
    buy(account, shop, plan="basic")
    checkout(account, plan="business")
    shop.api.subscriptions[shop.last]["addons"] = []
    shop.api.pay(shop.last)
    tell(account, shop, "subscription.authenticated")
    found = now_has(account)
    assert (found["plan"], found["next"]["status"]) == ("basic", "scheduled")


def test_a_cheaper_plan_starts_when_the_paid_time_ends(
    make_account: MakeAccount, shop: Shop, owner_engine: Engine
) -> None:
    account = make_account()
    old = buy(account, shop, plan="business")
    pass_time(owner_engine, shop, 10)
    quote = account.call("POST", "/billing/quote", json=change("basic", 5)).json()
    assert (quote["due_now"], quote["immediate"], in_days(quote["starts_at"])) == (0, False, 20)
    checkout(account, plan="basic", seats=5)
    new = shop.last
    shop.api.pay(new)
    tell(account, shop, "subscription.authenticated")
    found = now_has(account)
    assert (found["plan"], found["cancel_at_end"]) == ("business", True)
    assert (found["next"]["plan"], found["next"]["seats"]) == ("basic", 5)
    assert shop.api.subscriptions[old]["cancel_at_cycle_end"]
    pass_time(owner_engine, shop, 20)
    # The new plan counts from its first day on, even if its charge comes some hours later.
    assert now_has(account)["plan"] == "basic"
    for key in (old, new):
        shop.api.charge(key)
        tell(account, shop, "subscription.charged", key)
    found = now_has(account)
    assert (found["plan"], found["status"], in_days(found["access_until"])) == (
        "basic",
        "active",
        30,
    )


def test_an_interrupted_change_ends_the_old_subscription_later(
    make_account: MakeAccount, shop: Shop, owner_engine: Engine
) -> None:
    account = make_account()
    old = buy(account, shop, plan="basic")
    checkout(account, plan="business")
    shop.api.pay(shop.last)

    def no_cancel(request: httpx2.Request) -> httpx2.Response | None:
        return httpx2.Response(503) if request.url.path.endswith("/cancel") else None

    shop.broken = no_cancel
    tell(account, shop, "subscription.authenticated")
    # The customer has what is paid for, and the old one is not forgotten.
    assert now_has(account)["plan"] == "business"
    assert shop.api.subscriptions[old]["status"] == "active"
    shop.broken = lambda _: None
    # It was cancelled at the provider, but the answer got lost.
    shop.api.subscriptions[old]["status"] = "cancelled"
    with owner_engine.begin() as conn:
        conn.execute(
            text("UPDATE billing_webhook_events SET received_at = received_at - interval '5 min'")
        )
    reconcile()
    with owner_engine.connect() as conn:
        states = conn.scalars(
            text("SELECT status FROM subscriptions WHERE provider IS NOT NULL ORDER BY created_at")
        ).all()
    assert states == ["ended", "active"]


def test_a_second_checkout_closes_the_first(make_account: MakeAccount, shop: Shop) -> None:
    account = make_account()
    checkout(account, plan="basic")
    first = shop.last
    checkout(account, plan="business")
    assert shop.api.subscriptions[first]["status"] == "cancelled"
    # Someone paid, and the news about it is still on its way. That payment must not get lost.
    second = shop.last
    shop.api.pay(second)
    refused = account.call("POST", "/billing/checkout", json=change("basic"))
    assert (refused.status_code, refused.json()["error"]["code"]) == (409, "payment_arrived")
    assert shop.last == second
    tell(account, shop, "subscription.activated", second)
    assert now_has(account)["plan"] == "business"


def test_a_cancelled_subscription_stays_until_its_end(
    make_account: MakeAccount, shop: Shop, owner_engine: Engine
) -> None:
    account = make_account()
    assert account.call("POST", "/billing/cancel").status_code == 409
    key = buy(account, shop)
    found = account.call("POST", "/billing/cancel").json()
    assert (found["status"], found["cancel_at_end"]) == ("active", True)
    assert account.call("POST", "/billing/cancel").status_code == 409
    pass_time(owner_engine, shop, 29)
    assert now_has(account)["status"] == "active"
    pass_time(owner_engine, shop, 1)
    shop.api.charge(key)
    tell(account, shop, "subscription.cancelled")
    # No grace: nobody expects another payment.
    assert now_has(account)["status"] == "ended"


def test_what_a_checkout_refuses(make_account: MakeAccount, shop: Shop) -> None:
    account = make_account()
    add_people(account, 3)

    def code(**wanted: Any) -> tuple[int, str]:
        refused = account.call("POST", "/billing/checkout", json=change(**wanted))
        return refused.status_code, refused.json()["error"]["code"]

    assert code(seats=2) == (409, "too_few_seats")
    assert code(plan="enterprise") == (404, "not_found")
    assert code(plan="gold") == (404, "not_found")
    assert code(seats=0) == (422, "validation_error")
    buy(account, shop, seats=3)
    assert code(seats=3) == (409, "no_change")
    for status, expected in (
        (401, "provider_setup"),
        (500, "provider_busy"),
        (400, "provider_refused"),
    ):
        shop.broken = lambda _, s=status: httpx2.Response(s, json={"error": {}})
        assert code(seats=5) == (502, expected)
    shop.broken = lambda _: None
    assert now_has(account)["next"] is None


def test_who_may_see_and_change_the_subscription(
    make_account: MakeAccount, add_member: AddMember, shop: Shop
) -> None:
    owner = make_account()
    for role, allowed in (("admin", 200), ("hr_manager", 403), ("employee", 403)):
        person = make_account()
        add_member(owner.org_id, person.email, role)
        person.org_id = owner.org_id
        assert person.call("GET", "/billing/subscription").status_code == allowed
        assert person.call("GET", "/billing/invoices").status_code == allowed
        assert person.call("POST", "/billing/checkout", json=change()).status_code == allowed
        assert person.call("POST", "/billing/cancel").status_code == (
            409 if allowed == 200 else 403
        )


# Limits


def test_seats_are_a_limit_also_for_parallel_requests(
    make_account: MakeAccount, shop: Shop
) -> None:
    account = make_account()
    buy(account, shop, seats=5)
    assert add_people(account, 3) == [201] * 3
    results: list[int] = []
    threads = [
        threading.Thread(target=lambda i=i: results.extend(add_people(account, 1, 10 + i)))
        for i in range(6)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sorted(results) == [201, 201, 409, 409, 409, 409]
    people = account.call("GET", "/employees").json()["items"]
    # A free seat can be used again, but nobody comes back into a full organization.
    assert account.call("DELETE", f"/employees/{people[0]['id']}").status_code == 204
    assert add_people(account, 1, 20) == [201]
    back = account.call("PATCH", f"/employees/{people[0]['id']}", json={"status": "active"})
    assert (back.status_code, back.json()["error"]["code"]) == (409, "seat_limit")


def test_nobody_adds_employees_between_choosing_seats_and_paying(
    make_account: MakeAccount, shop: Shop
) -> None:
    account = make_account()
    assert add_people(account, 1) == [201]
    checkout(account, seats=2)
    assert add_people(account, 2, start=1) == [201, 409]
    # Choosing more seats replaces the first choice.
    checkout(account, seats=3)
    assert add_people(account, 2, start=2) == [201, 409]
    shop.api.pay(shop.last)
    tell(account, shop, "subscription.activated")
    assert now_has(account)["seats"] == {"used": 3, "limit": 3}


def test_a_smaller_plan_that_waits_limits_the_seats_already(
    make_account: MakeAccount, shop: Shop
) -> None:
    account = make_account()
    buy(account, shop, seats=10)
    checkout(account, seats=1)
    shop.api.pay(shop.last)
    tell(account, shop, "subscription.authenticated")
    assert now_has(account)["next"]["status"] == "scheduled"
    assert add_people(account, 2) == [201, 409]


def test_a_plan_without_a_feature_refuses_it(
    make_account: MakeAccount,
    shop: Shop,
    stand: Stand,  # noqa: F811
) -> None:
    get_storage().create_bucket()
    account = make_account()
    buy(account, shop, plan="basic")
    refused = ask(account, "attendance")
    assert (refused.status_code, refused.json()["error"]["code"]) == (403, "plan_feature")
    policy = account.call("GET", "/policies").json()[0]
    pictures = {"record_activity": True, "take_screenshots": True}
    refused = account.call("PATCH", f"/policies/{policy['id']}", json=pictures)
    assert (refused.status_code, refused.json()["error"]["code"]) == (403, "plan_feature")
    turn_on(account)
    refused = account.call("POST", "/ai/insights", json={"question": "Who was late yesterday?"})
    assert (refused.status_code, refused.json()["error"]["code"]) == (403, "plan_feature")


def test_the_ai_allowance_belongs_to_the_plan(
    make_account: MakeAccount,
    shop: Shop,
    stand: Stand,  # noqa: F811
) -> None:
    account = make_account()
    buy(account, shop, plan="business", seats=2)
    assert account.call("GET", "/ai/settings").json()["tokens_per_month"] == 100_000
    assert now_has(account)["ai_tokens"] == {"used": 0, "limit": 100_000}


def test_agents_follow_the_plan(
    org: Org,  # noqa: F811
    new_client: MakeClient,
    shop: Shop,
    owner_engine: Engine,
) -> None:
    get_storage().create_bucket()
    allow_everything(org.owner)
    policy = org.owner.call("GET", "/policies").json()[0]
    pictures = {"take_screenshots": True, "only_scheduled_hours": False}
    assert org.owner.call("PATCH", f"/policies/{policy['id']}", json=pictures).status_code == 200
    agent = link(new_client, org.owner, org.employee("Ravi Kumar"))

    def policy_now() -> dict[str, Any]:
        found: dict[str, Any] = agent.call("policy", method="GET").json()
        return found

    trial = policy_now()
    assert (trial["take_screenshots"], len(trial["windows"])) == (True, 1)
    # Basic has no screenshots, so the notice does not name them any more.
    buy(org.owner, shop, plan="basic")
    basic = policy_now()
    assert basic["take_screenshots"] is False
    assert not any("picture" in line for line in basic["data_collected"])
    assert basic["notice_version"] != trial["notice_version"]
    stored = org.owner.call("GET", "/policies").json()[0]
    assert stored["take_screenshots"] is True
    body = {"notice_version": basic["notice_version"]}
    assert agent.call("notice", body).status_code == 200
    # After the end nothing is recorded, and late records from paid time still count.
    pass_time(owner_engine, shop, 40)
    ended = policy_now()
    assert (ended["windows"], ended["notice_version"]) == ([], trial["notice_version"])
    at = datetime.now(UTC) - timedelta(hours=1)
    kept = send(agent, activity=[span("active", at, 5), span("active", at - timedelta(days=5), 5)])
    assert kept.json()["stored"] == 1


def test_storage_is_a_limit(
    org: Org,  # noqa: F811
    new_client: MakeClient,
    shop: Shop,
    owner_engine: Engine,
) -> None:
    get_storage().create_bucket()
    allow_everything(org.owner)
    policy = org.owner.call("GET", "/policies").json()[0]
    pictures = {"take_screenshots": True, "only_scheduled_hours": False}
    org.owner.call("PATCH", f"/policies/{policy['id']}", json=pictures)
    agent = link(new_client, org.owner, org.employee("Ravi Kumar"))
    first = agent.call("screenshots", describe(picture()))
    assert first.json()["status"] == "upload"
    with owner_engine.begin() as conn:
        conn.execute(text("UPDATE screenshots SET status = 'stored', size_bytes = 2000000000"))
        conn.execute(text("UPDATE subscriptions SET seats = 1"))
        conn.execute(
            text(
                "UPDATE subscriptions SET plan_id = p.id FROM subscription_plans p"
                " WHERE p.key = 'professional'"
            )
        )
    with Redis.from_url(get_settings().redis_url.get_secret_value()) as redis:
        redis.flushdb()
    second = agent.call("screenshots", describe(picture()))
    assert second.json()["status"] == "discard"


def test_usage_is_counted_for_each_day_and_reported(
    make_account: MakeAccount, shop: Shop, add_member: AddMember
) -> None:
    get_storage().create_bucket()
    account = make_account()
    buy(account, shop, seats=4)
    add_people(account, 3)
    record_usage()
    person = account.call("GET", "/employees").json()["items"][0]
    account.call("DELETE", f"/employees/{person['id']}")
    record_usage()
    today = str(datetime.now(UTC).date())
    (row,) = rows(account, "subscription", first_day=today, last_day=today)
    assert row["Active employees"] == "3"
    assert (row["Plan"], row["Seats"]) == ("Professional", "4")
    manager = make_account()
    add_member(account.org_id, manager.email, "hr_manager")
    manager.org_id = account.org_id
    assert ask(manager, "subscription").status_code == 403


def test_half_a_configuration_does_not_start() -> None:
    values = get_settings().model_dump()
    with pytest.raises(ValueError, match="WP_BILLING_PROVIDER needs"):
        Settings(**{**values, "billing_provider": "razorpay", "billing_key_id": "x"})
