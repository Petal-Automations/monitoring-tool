import os
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from redis import Redis as SyncRedis
from redis.asyncio import Redis
from sqlalchemy import Engine, text
from sqlalchemy.exc import DBAPIError

from app.admin import cli
from app.billing.api_usage import flush, key_of
from app.billing.tasks import record_usage
from app.core.config import get_settings
from app.main import app
from app.worker.maintenance import purge_insights
from tests.conftest import Account, login
from tests.test_billing import Shop, add_people, buy, now_has, shop  # noqa: F401
from tests.test_tenancy import AddMember, MakeAccount

REASON = {"reason": "Asked for by phone"}


@pytest.fixture(autouse=True)
def price_list(owner_engine: Engine) -> Iterator[None]:
    """Put the price list back after tests that change it."""
    with owner_engine.connect() as conn:
        plans = conn.execute(text("SELECT * FROM subscription_plans")).mappings().all()
        prices = conn.execute(text("SELECT * FROM plan_prices")).mappings().all()
    yield
    with owner_engine.begin() as conn:
        for table in ("subscriptions", "provider_prices", "plan_prices", "subscription_plans"):
            conn.execute(text(f"DELETE FROM {table}"))
        for table, rows in (("subscription_plans", plans), ("plan_prices", prices)):
            names = list(rows[0])
            values = ", ".join(f":{name}" for name in names)
            conn.execute(
                text(f"INSERT INTO {table} ({', '.join(names)}) VALUES ({values})"),
                [dict(row) for row in rows],
            )


@pytest.fixture
def staff(
    make_account: MakeAccount, owner_engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> Account:
    account = make_account(org="Platform")
    monkeypatch.setattr(get_settings(), "migration_database_url", _Url())
    assert cli.main(["add", account.email]) == 0
    # As if a code had been checked. The real way is in test_second_factor.py.
    with owner_engine.begin() as conn:
        conn.execute(text("UPDATE user_sessions SET second_factor_at = now()"))
    return account


class _Url:
    def get_secret_value(self) -> str:
        return os.environ["WP_MIGRATION_DATABASE_URL"]


def admin_operations() -> list[tuple[str, str]]:
    return [
        (method.upper(), path)
        for path, operations in app.openapi()["paths"].items()
        if path.startswith("/api/v1/admin")
        for method in operations
    ]


# Who gets in


@pytest.mark.parametrize(("method", "path"), admin_operations())
def test_nobody_else_reaches_the_platform_area(
    make_account: MakeAccount, method: str, path: str
) -> None:
    owner = make_account()
    url = path.replace("{id}", owner.org_id).replace("{key}", "basic")
    body = {} if method != "GET" else None
    refused = owner.client.request(method, url, json=body, headers=owner.headers)
    assert (refused.status_code, refused.json()["error"]["code"]) == (404, "not_found")
    assert owner.client.request(method, url, json=body).status_code == 401


def test_there_are_operations_to_check() -> None:
    assert len(admin_operations()) >= 15


def test_only_the_database_owner_adds_staff(
    make_account: MakeAccount,
    staff: Account,
    app_engine: Engine,
    owner_engine: Engine,
    capsys: pytest.CaptureFixture[str],
) -> None:
    other = make_account()
    with app_engine.connect() as conn, pytest.raises(DBAPIError, match="permission denied"):
        conn.execute(text("INSERT INTO platform_admins (user_id) SELECT id FROM users LIMIT 1"))
    assert cli.main(["add", "nobody@example.com"]) == 1
    assert cli.main(["list"]) == 0
    assert capsys.readouterr().out.splitlines()[-1] == staff.email
    me = other.client.get("/api/v1/auth/me", headers=other.auth).json()
    assert me["is_platform_admin"] is False
    assert staff.call("GET", "/auth/me").json()["is_platform_admin"] is True
    # Removing someone works from the next request on.
    assert staff.call("GET", "/admin/overview").status_code == 200
    assert cli.main(["remove", staff.email]) == 0
    assert staff.call("GET", "/admin/overview").status_code == 404
    with owner_engine.connect() as conn:
        actions = conn.scalars(text("SELECT action FROM admin_actions ORDER BY created_at")).all()
    assert actions == ["staff_added", "staff_removed"]


def test_an_old_session_does_not_open_the_platform_area(
    staff: Account, owner_engine: Engine
) -> None:
    with owner_engine.begin() as conn:
        conn.execute(text("UPDATE user_sessions SET created_at = now() - interval '13 hours'"))
    refused = staff.call("GET", "/admin/overview")
    assert (refused.status_code, refused.json()["error"]["code"]) == (403, "sign_in_again")
    assert staff.call("GET", "/members").status_code == 200


def test_the_database_itself_guards_the_platform(
    make_account: MakeAccount, staff: Account, app_engine: Engine
) -> None:
    """Holds even for an endpoint that forgets to ask who is calling."""
    other = make_account()
    staff.call(
        "PATCH", f"/admin/organizations/{other.org_id}", json={"status": "suspended"} | REASON
    )
    with app_engine.connect() as conn:
        for query in (
            "admin_organizations(NULL, NULL, NULL, 10, 0)",
            "admin_subscriptions(NULL)",
            "admin_totals()",
            "admin_actions",
        ):
            assert conn.execute(text(f"SELECT * FROM {query}")).all() == [], query
        assert conn.execute(text("UPDATE plan_prices SET is_active = false")).rowcount == 0
        assert conn.execute(text("UPDATE subscription_plans SET is_public = true")).rowcount == 0
    for statement in (
        "UPDATE plan_prices SET amount = 100",
        "DELETE FROM subscription_plans",
        "UPDATE admin_actions SET action = 'x'",
        "DELETE FROM admin_actions",
    ):
        with app_engine.connect() as conn, pytest.raises(DBAPIError, match="permission denied"):
            conn.execute(text(statement))
    with app_engine.connect() as conn, pytest.raises(DBAPIError, match="row-level security"):
        conn.execute(
            text(
                "INSERT INTO plan_prices (id, plan_id, interval, amount, currency, is_active)"
                " SELECT gen_random_uuid(), id, 'month', 100, 'INR', false FROM subscription_plans"
            )
        )


# Organizations


def test_organizations_are_listed_with_numbers_only(
    make_account: MakeAccount, staff: Account
) -> None:
    other = make_account(org="Beta Corp")
    add_people(other, 2)
    found = staff.call("GET", "/admin/organizations", params={"search": "beta"}).json()
    assert (found["total"], found["items"][0]["name"]) == (1, "Beta Corp")
    assert (found["items"][0]["employees"], found["items"][0]["members"]) == (2, 1)
    detail = staff.call("GET", f"/admin/organizations/{other.org_id}")
    assert [o["email"] for o in detail.json()["owners"]] == [other.email]
    assert "Person 0" not in detail.text
    assert staff.call("GET", f"/admin/organizations/{uuid.uuid4()}").status_code == 404
    assert (
        staff.call("GET", "/admin/organizations", params={"status": "suspended"}).json()["total"]
        == 0
    )
    overview = staff.call("GET", "/admin/overview").json()
    assert (overview["totals"]["organizations"], overview["totals"]["employees"]) == (2, 2)


def test_a_suspended_organization_is_told_why(make_account: MakeAccount, staff: Account) -> None:
    other = make_account()
    url = f"/admin/organizations/{other.org_id}"
    assert staff.call("PATCH", url, json={"status": "suspended"}).status_code == 422
    changed = staff.call("PATCH", url, json={"status": "suspended"} | REASON)
    assert changed.json()["status"] == "suspended"
    assert other.call("GET", "/members").json()["error"]["code"] == "organization_suspended"
    staff.call("PATCH", url, json={"status": "active"} | REASON)
    entries = other.call("GET", "/audit-logs").json()["items"]
    assert [e["action"] for e in entries[:2]] == [
        "platform.organization_restored",
        "platform.organization_suspended",
    ]
    assert entries[1]["details"]["reason"] == REASON["reason"]
    log = staff.call("GET", "/admin/audit-logs", params={"about": other.org_id}).json()
    assert (log["total"], log["items"][0]["reason"]) == (2, REASON["reason"])


# Plans


def given(seats: int = 40, days: int = 90, plan: str = "enterprise") -> dict[str, Any]:
    until = (datetime.now(UTC) + timedelta(days=days)).isoformat()
    return {"plan": plan, "seats": seats, "until": until} | REASON


def test_an_individual_plan_ends_by_itself(
    make_account: MakeAccount,
    staff: Account,
    shop: Shop,  # noqa: F811
    owner_engine: Engine,
) -> None:
    other = make_account()
    add_people(other, 2)
    url = f"/admin/organizations/{other.org_id}/plan"
    assert staff.call("POST", url, json=given(seats=1)).status_code == 409
    assert staff.call("POST", url, json=given(days=-1)).status_code == 422
    assert staff.call("POST", url, json=given(plan="none")).status_code == 404
    assert staff.call("POST", url, json=given()).json()["plan"]["status"] == "granted"
    found = now_has(other)
    assert (found["status"], found["plan"], found["seats"]["limit"]) == (
        "granted",
        "enterprise",
        40,
    )
    with owner_engine.begin() as conn:
        conn.execute(
            text(
                "UPDATE subscriptions SET access_from = access_from - interval '91 days', "
                "access_until = access_until - interval '91 days'"
            )
        )
    assert now_has(other)["status"] == "ended"


def test_an_individual_plan_can_be_ended_and_a_paid_one_not(
    make_account: MakeAccount,
    staff: Account,
    shop: Shop,  # noqa: F811
) -> None:
    other = make_account()
    url = f"/admin/organizations/{other.org_id}/plan"
    staff.call("POST", url, json=given())
    assert staff.call("POST", f"{url}/end", json=REASON).json()["plan"]["status"] == "ended"
    assert now_has(other)["status"] == "ended"
    buy(other, shop, plan="professional", seats=10, interval="year")
    for refused in (
        staff.call("POST", url, json=given()),
        staff.call("POST", f"{url}/end", json=REASON),
    ):
        assert refused.status_code == 409
    assert now_has(other)["status"] == "active"
    overview = staff.call("GET", "/admin/overview").json()
    assert overview["monthly_income"] == [{"currency": "INR", "amount": 249167}]
    assert overview["plans"] == {"trial": 1, "active": 1}


def test_staff_creates_a_plan_that_a_customer_can_buy(
    make_account: MakeAccount,
    staff: Account,
    shop: Shop,  # noqa: F811
) -> None:
    other = make_account()
    plan = {
        "key": "starter",
        "name": "Starter",
        "features": ["reports"],
        "storage_mb_per_seat": 500,
        "ai_tokens_per_seat": 0,
        "max_seats": 5,
        "is_public": True,
        "position": 0,
    }
    assert staff.call("POST", "/admin/plans", json=plan).status_code == 201
    assert staff.call("POST", "/admin/plans", json=plan).status_code == 409
    price = {"interval": "month", "amount": 9900}
    assert staff.call("POST", "/admin/plans/starter/prices", json=price).status_code == 200
    public = {p["key"]: p for p in other.client.get("/api/v1/billing/plans").json()}
    assert public["starter"]["prices"][0]["amount"] == 9900
    buy(other, shop, plan="starter", seats=5)
    # A new price is for new customers only.
    staff.call("POST", "/admin/plans/starter/prices", json={"interval": "month", "amount": 19900})
    assert now_has(other)["recurring"] == 49500
    changed = staff.call("PATCH", "/admin/plans/starter", json={"features": ["reports", "ai"]})
    assert changed.json()["features"] == ["ai", "reports"]
    assert now_has(other)["features"] == ["ai", "reports"]
    gone = staff.call(
        "POST", "/admin/plans/starter/prices", json={"interval": "month", "amount": None}
    )
    assert [p["is_active"] for p in gone.json()["prices"]] == [False, False]
    actions = [a["action"] for a in staff.call("GET", "/admin/audit-logs").json()["items"]]
    assert actions == [
        "price_changed",
        "plan_changed",
        "price_changed",
        "price_changed",
        "plan_created",
        "staff_added",
    ]


# People


def test_a_disabled_account_is_out_at_once(make_account: MakeAccount, staff: Account) -> None:
    other = make_account()
    found = staff.call("GET", "/admin/users", params={"search": other.email[:8]}).json()
    user = found["items"][0]
    assert (found["total"], user["email"], user["disabled"]) == (1, other.email, False)
    url = f"/admin/users/{user['id']}"
    assert staff.call("PATCH", url, json={"disabled": True} | REASON).json()["disabled"] is True
    assert other.call("GET", "/members").status_code == 401
    assert login(other.client, other.email).status_code == 401
    staff.call("PATCH", url, json={"disabled": False} | REASON)
    assert login(other.client, other.email).status_code == 200
    me = staff.call("GET", "/auth/me").json()["user"]["id"]
    refused = staff.call("PATCH", f"/admin/users/{me}", json={"disabled": True} | REASON)
    assert refused.json()["error"]["code"] == "is_staff"


# Support access


def ask(staff: Account, other: Account, hours: int = 2) -> str:
    asked = staff.call(
        "POST",
        f"/admin/organizations/{other.org_id}/support-access",
        json={"hours": hours} | REASON,
    )
    assert asked.status_code == 201, asked.text
    return str(asked.json()["id"])


def look(staff: Account, other: Account, path: str = "/employees", method: str = "GET") -> Any:
    return staff.call(method, path, headers={"X-Organization-ID": other.org_id})


def test_support_looks_in_only_while_the_organization_allows_it(
    make_account: MakeAccount, staff: Account, owner_engine: Engine
) -> None:
    other = make_account()
    add_people(other, 1)
    access = ask(staff, other)
    assert look(staff, other).status_code == 404
    waiting = other.call("GET", "/support-access").json()
    assert [(w["status"], w["reason"]) for w in waiting] == [("waiting", REASON["reason"])]
    allowed = other.call("POST", f"/support-access/{access}", json={"answer": "allow"})
    assert allowed.json()["status"] == "open"

    assert look(staff, other).json()["total"] == 1
    mine = staff.call("GET", "/auth/me").json()["memberships"]
    seen = next(m for m in mine if m["organization_id"] == other.org_id)
    assert (seen["role_key"], seen["employee_id"]) == ("support", None)
    # Nothing about work, and no changes.
    for path in ("/activity/timeline", "/screenshots", "/attendance", "/audit-logs", "/live",
                 "/reports", "/support-access"):  # fmt: skip
        assert look(staff, other, path).status_code in (403, 422), path
    assert (
        staff.call(
            "POST", "/departments", json={"name": "X1"}, headers={"X-Organization-ID": other.org_id}
        ).status_code
        == 403
    )
    views = other.call("GET", "/audit-logs", params={"action": "support.viewed"}).json()
    assert views["items"][-1]["details"] == {"page": "/api/v1/employees"}

    # Another member of the staff gets nothing from this.
    colleague = make_account()
    cli.main(["add", colleague.email])
    assert look(colleague, other).status_code == 404
    with owner_engine.begin() as conn:
        conn.execute(text("UPDATE support_access SET expires_at = now() - interval '1 second'"))
    assert look(staff, other).status_code == 404
    assert other.call("GET", "/support-access").json()[0]["status"] == "ended"


def test_support_access_can_be_refused_and_ended(
    make_account: MakeAccount, staff: Account, add_member: AddMember
) -> None:
    other = make_account()
    refused = ask(staff, other)
    url = f"/support-access/{refused}"
    # An own request cannot be answered, even by an owner.
    add_member(other.org_id, staff.email, "owner")
    itself = staff.call(
        "POST", url, json={"answer": "allow"}, headers={"X-Organization-ID": other.org_id}
    )
    assert itself.json()["error"]["code"] == "own_request"
    members = other.call("GET", "/members").json()["items"]
    membership = next(m["id"] for m in members if m["email"] == staff.email)
    other.call("DELETE", f"/members/{membership}")

    assert other.call("POST", url, json={"answer": "end"}).json()["status"] == "ended"
    assert other.call("POST", url, json={"answer": "allow"}).status_code == 409
    second = ask(staff, other)
    other.call("POST", f"/support-access/{second}", json={"answer": "allow"})
    assert look(staff, other).status_code == 200
    other.call("POST", f"/support-access/{second}", json={"answer": "end"})
    assert look(staff, other).status_code == 404


def test_support_ends_with_the_job(make_account: MakeAccount, staff: Account) -> None:
    other = make_account()
    access = ask(staff, other)
    other.call("POST", f"/support-access/{access}", json={"answer": "allow"})
    assert look(staff, other).status_code == 200
    cli.main(["remove", staff.email])
    assert look(staff, other).status_code == 404
    assert len(staff.call("GET", "/auth/me").json()["memberships"]) == 1


# Health


def test_health_shows_jobs_that_failed(
    staff: Account, monkeypatch: pytest.MonkeyPatch, owner_engine: Engine
) -> None:
    def state() -> dict[str, Any]:
        jobs = staff.call("GET", "/admin/system-health").json()["jobs"]
        return next(j for j in jobs if j["name"] == "maintenance.purge_insights")

    found = staff.call("GET", "/admin/system-health").json()
    assert {p["name"]: p["status"] for p in found["parts"]} == {
        "database": "ok", "redis": "ok", "storage": "ok",
    }  # fmt: skip
    assert [q["waiting"] for q in found["queues"]] == [0, 0, 0]
    assert state()["status"] == "never"
    purge_insights.apply()
    assert state()["status"] == "ok"
    with owner_engine.begin() as conn:
        conn.execute(text("UPDATE job_runs SET succeeded_at = now() - interval '2 hours'"))
    assert state()["status"] == "late"
    monkeypatch.setattr("app.worker.maintenance.for_each_organization", lambda *_: 1 / 0)
    purge_insights.apply()
    assert (state()["status"], state()["error"]) == ("failed", "ZeroDivisionError")


def test_calls_to_the_api_are_counted_for_each_organization(
    make_account: MakeAccount,
    staff: Account,
    running_app: TestClient,
    owner_engine: Engine,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    portal = running_app.portal
    assert portal
    account, other = make_account(), make_account()
    portal.call(flush)
    record_usage()

    def calls(of: Account) -> int:
        seen = staff.client.get(
            f"/api/v1/admin/organizations/{of.org_id}", headers=staff.headers
        ).json()
        return int(seen["usage"][-1]["api_requests"])

    before = calls(account), calls(other)
    for _ in range(3):
        assert account.call("GET", "/employees").status_code == 200
    # Somebody else's organization is not charged with refused calls.
    account.org_id, own = other.org_id, account.org_id
    assert account.call("GET", "/employees").status_code == 404
    account.org_id = own

    # Without Redis the numbers wait, and nothing is counted twice afterwards.
    with monkeypatch.context() as patched:
        gone = Redis.from_url("redis://127.0.0.1:1")
        patched.setattr("app.billing.api_usage.get_redis", lambda: gone)
        portal.call(flush)
    portal.call(flush)
    portal.call(flush)
    record_usage()
    record_usage()
    assert (calls(account), calls(other)) == (before[0] + 3, before[1])

    # Calls after the last run of a day still reach that day.
    with owner_engine.begin() as db:
        db.execute(text("UPDATE usage_records SET day = day - 1, api_requests = 0"))
    today = datetime.now(UTC).date()
    with SyncRedis.from_url(get_settings().redis_url.get_secret_value()) as redis:
        redis.rename(key_of(today), key_of(today - timedelta(days=1)))
    record_usage()
    seen = staff.client.get(
        f"/api/v1/admin/organizations/{account.org_id}", headers=staff.headers
    ).json()
    assert [day["api_requests"] for day in seen["usage"]] == [before[0] + 3, 0]
