"""Cross-tenant access, role escalation and the database's own isolation."""

import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import pytest
from sqlalchemy import Engine, text
from sqlalchemy.exc import DBAPIError

from app.models import Base
from tests.conftest import Account

MakeAccount = Callable[..., Account]
AddMember = Callable[[str, str, str], str]


def role_ids(account: Account) -> dict[str, str]:
    return {r["key"]: r["id"] for r in account.call("GET", "/roles").json()}


@pytest.fixture
def two_tenants(make_account: MakeAccount) -> tuple[Account, Account]:
    return make_account(org="Alpha Corp"), make_account(org="Beta Corp")


def test_every_tenant_endpoint_refuses_another_organization(
    two_tenants: tuple[Account, Account],
) -> None:
    alpha, beta = two_tenants
    member = beta.call("GET", "/members").json()["items"][0]["id"]
    role = role_ids(beta)["admin"]
    attempts: list[tuple[str, str, Any]] = [
        ("GET", f"/organizations/{beta.org_id}", None),
        ("PATCH", f"/organizations/{beta.org_id}", {"name": "Taken"}),
        ("GET", f"/organizations/{beta.org_id}/settings", None),
        ("PATCH", f"/organizations/{beta.org_id}/settings", {"week_start": 3}),
        ("GET", "/members", None),
        ("PATCH", f"/members/{member}", {"role_id": role}),
        ("DELETE", f"/members/{member}", None),
        ("GET", "/roles", None),
        ("GET", "/roles/permissions", None),
        ("POST", "/roles", {"name": "Spy", "permissions": []}),
        ("PATCH", f"/roles/{role}", {"name": "Taken"}),
        ("DELETE", f"/roles/{role}", None),
        ("GET", "/audit-logs", None),
    ]
    for method, path, body in attempts:
        response = alpha.call(method, path, json=body, headers={"X-Organization-ID": beta.org_id})
        assert response.status_code == 404, (method, path, response.text)
        anonymous = alpha.client.request(
            method, f"/api/v1{path}", json=body, headers={"X-Organization-ID": beta.org_id}
        )
        assert anonymous.status_code == 401, (method, path)
    assert beta.call("GET", f"/organizations/{beta.org_id}").json()["name"] == "Beta Corp"


def test_ids_of_another_tenant_fail_inside_own_context(
    two_tenants: tuple[Account, Account],
) -> None:
    alpha, beta = two_tenants
    their_member = beta.call("GET", "/members").json()["items"][0]["id"]
    their_role = role_ids(beta)["employee"]
    my_member = alpha.call("GET", "/members").json()["items"][0]["id"]
    assert alpha.call("DELETE", f"/members/{their_member}").status_code == 404
    assert alpha.call("PATCH", f"/roles/{their_role}", json={"name": "Xx"}).status_code == 404
    swap = alpha.call("PATCH", f"/members/{my_member}", json={"role_id": their_role})
    assert swap.status_code == 404


def test_lists_contain_only_own_data(two_tenants: tuple[Account, Account]) -> None:
    alpha, beta = two_tenants
    assert [m["email"] for m in alpha.call("GET", "/members").json()["items"]] == [alpha.email]
    orgs = alpha.call("GET", "/organizations").json()
    assert (orgs["total"], orgs["items"][0]["name"]) == (1, "Alpha Corp")
    found = alpha.call("GET", "/members", params={"search": beta.email}).json()
    assert found["total"] == 0


def test_organization_header_is_required_and_validated(make_account: MakeAccount) -> None:
    account = make_account()
    url = "/api/v1/members"
    assert account.client.get(url, headers=account.auth).status_code == 422
    bad = account.call("GET", "/members", headers={"X-Organization-ID": "1 OR 1=1"})
    assert bad.status_code == 422
    missing = account.call("GET", "/members", headers={"X-Organization-ID": str(uuid.uuid4())})
    assert missing.status_code == 404


def test_database_hides_rows_without_context(
    two_tenants: tuple[Account, Account], app_engine: Engine
) -> None:
    """Holds even for a query that forgets its tenant filter."""
    alpha, beta = two_tenants
    tables = [
        "organizations",
        "organization_settings",
        "organization_memberships",
        "roles",
        "audit_logs",
    ]
    with app_engine.connect() as conn:
        for table in tables:
            assert conn.scalar(text(f"SELECT count(*) FROM {table}")) == 0, table
        conn.execute(text("SELECT set_config('app.current_org_id', :o, true)"), {"o": alpha.org_id})
        for table in tables:
            column = "id" if table == "organizations" else "organization_id"
            seen = set(conn.scalars(text(f"SELECT DISTINCT {column}::text FROM {table}")))
            assert seen == {alpha.org_id}, table
        changed = conn.execute(
            text("UPDATE organizations SET name = 'x' WHERE id = :o"), {"o": beta.org_id}
        )
        assert changed.rowcount == 0


def test_database_refuses_writes_into_another_tenant(
    two_tenants: tuple[Account, Account], app_engine: Engine
) -> None:
    alpha, beta = two_tenants
    with app_engine.connect() as conn:
        conn.execute(text("SELECT set_config('app.current_org_id', :o, true)"), {"o": alpha.org_id})
        with pytest.raises(DBAPIError, match="row-level security"):
            conn.execute(
                text(
                    "INSERT INTO roles (id, organization_id, key, name, is_system, permissions)"
                    " VALUES (gen_random_uuid(), :o, 'x', 'x', false, '{}')"
                ),
                {"o": beta.org_id},
            )


@pytest.mark.parametrize(
    "statement", ["UPDATE audit_logs SET action = 'x'", "DELETE FROM audit_logs"]
)
def test_audit_log_is_append_only(app_engine: Engine, statement: str) -> None:
    with app_engine.connect() as conn, pytest.raises(DBAPIError, match="permission denied"):
        conn.execute(text(statement))


def test_every_tenant_table_has_row_level_security(owner_engine: Engine) -> None:
    """Fails when a later migration adds a tenant table without a policy."""
    expected = {t.name for t in Base.metadata.sorted_tables if "organization_id" in t.columns}
    with owner_engine.connect() as conn:
        protected = set(
            conn.scalars(
                text(
                    "SELECT c.relname FROM pg_class c WHERE c.relrowsecurity"
                    " AND EXISTS (SELECT 1 FROM pg_policy p WHERE p.polrelid = c.oid)"
                )
            )
        )
    assert expected | {"organizations"} <= protected


def test_context_does_not_leak_between_requests(
    two_tenants: tuple[Account, Account],
) -> None:
    alpha, beta = two_tenants

    def names(i: int) -> tuple[str, str]:
        account, name = ((alpha, "Alpha Corp"), (beta, "Beta Corp"))[i % 2]
        return account.call("GET", f"/organizations/{account.org_id}").json()["name"], name

    with ThreadPoolExecutor(8) as pool:
        assert all(got == want for got, want in pool.map(names, range(60)))


def test_role_permissions_are_enforced(make_account: MakeAccount, add_member: AddMember) -> None:
    owner, person = make_account(), make_account()
    add_member(owner.org_id, person.email, "employee")
    person.org_id = owner.org_id
    assert person.call("GET", f"/organizations/{owner.org_id}").status_code == 200
    for method, path, body in [
        ("GET", "/members", None),
        ("GET", "/roles", None),
        ("GET", "/audit-logs", None),
        ("POST", "/roles", {"name": "Mine", "permissions": []}),
        ("PATCH", f"/organizations/{owner.org_id}", {"name": "Mine"}),
    ]:
        assert person.call(method, path, json=body).status_code == 403, (method, path)


def test_permissions_are_configurable(make_account: MakeAccount, add_member: AddMember) -> None:
    owner, person = make_account(), make_account()
    add_member(owner.org_id, person.email, "employee")
    person.org_id = owner.org_id
    employee = role_ids(owner)["employee"]
    granted = {"permissions": ["organization.read", "members.read"]}
    assert owner.call("PATCH", f"/roles/{employee}", json=granted).status_code == 200
    assert person.call("GET", "/members").status_code == 200
    unknown = owner.call("PATCH", f"/roles/{employee}", json={"permissions": ["root"]})
    assert unknown.status_code == 422


def test_no_privilege_escalation(make_account: MakeAccount, add_member: AddMember) -> None:
    owner, person = make_account(), make_account()
    created = owner.call(
        "POST",
        "/roles",
        json={
            "name": "Role helper",
            "permissions": ["roles.read", "roles.manage", "members.read", "members.manage"],
        },
    ).json()
    membership = add_member(owner.org_id, person.email, created["key"])
    person.org_id = owner.org_id
    roles = role_ids(owner)
    everything = {"name": "Boss", "permissions": ["audit.read"]}
    assert person.call("POST", "/roles", json=everything).status_code == 403
    widen = {"permissions": ["roles.manage", "audit.read"]}
    assert person.call("PATCH", f"/roles/{created['id']}", json=widen).status_code == 403
    for key in ("admin", "owner"):
        body = {"role_id": roles[key]}
        assert person.call("PATCH", f"/members/{membership}", json=body).status_code == 403


def test_admin_cannot_touch_owners(make_account: MakeAccount, add_member: AddMember) -> None:
    owner, admin = make_account(), make_account()
    mine = add_member(owner.org_id, admin.email, "admin")
    admin.org_id = owner.org_id
    roles = role_ids(owner)
    owner_membership = next(
        m["id"] for m in owner.call("GET", "/members").json()["items"] if m["is_owner"]
    )
    demote = {"role_id": roles["employee"]}
    assert admin.call("PATCH", f"/members/{owner_membership}", json=demote).status_code == 403
    assert admin.call("DELETE", f"/members/{owner_membership}").status_code == 403
    promote = {"role_id": roles["owner"]}
    assert admin.call("PATCH", f"/members/{mine}", json=promote).status_code == 403
    assert admin.call("PATCH", f"/roles/{roles['owner']}", json={"name": "X1"}).status_code == 403


def test_last_owner_stays_even_under_a_race(
    make_account: MakeAccount, add_member: AddMember
) -> None:
    a, b = make_account(), make_account()
    only = a.call("GET", "/members").json()["items"][0]["id"]
    assert a.call("DELETE", f"/members/{only}").status_code == 409

    second = add_member(a.org_id, b.email, "owner")
    b.org_id = a.org_id
    with ThreadPoolExecutor(2) as pool:
        jobs = [
            pool.submit(a.call, "DELETE", f"/members/{second}"),
            pool.submit(b.call, "DELETE", f"/members/{only}"),
        ]
        codes = sorted(j.result().status_code for j in jobs)
    assert codes[0] == 204
    assert codes[1] in (404, 409)


def test_removed_member_loses_access_at_once(
    make_account: MakeAccount, add_member: AddMember
) -> None:
    owner, person = make_account(), make_account()
    membership = add_member(owner.org_id, person.email, "admin")
    person.org_id = owner.org_id
    assert person.call("GET", "/members").status_code == 200
    assert owner.call("DELETE", f"/members/{membership}").status_code == 204
    assert person.call("GET", "/members").status_code == 404


def test_suspended_organization_is_blocked(make_account: MakeAccount, owner_engine: Engine) -> None:
    account = make_account()
    with owner_engine.begin() as conn:
        conn.execute(text("UPDATE organizations SET status = 'suspended'"))
    response = account.call("GET", "/members")
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "organization_suspended"


def test_settings_and_audit_trail(make_account: MakeAccount) -> None:
    account = make_account()
    url = f"/organizations/{account.org_id}/settings"
    updated = account.call("PATCH", url, json={"timezone": "Asia/Kolkata"})
    assert updated.json()["timezone"] == "Asia/Kolkata"
    assert account.call("PATCH", url, json={"timezone": "Mars/Base"}).status_code == 422
    assert account.call("PATCH", url, json={"organization_id": "x"}).status_code == 422
    assert account.call("PATCH", url, json={"timezone": None}).status_code == 422
    entries = account.call(
        "GET", "/audit-logs", params={"action": "organization.settings_updated"}
    ).json()
    assert entries["total"] == 1
    assert entries["items"][0]["details"] == {"timezone": {"from": "UTC", "to": "Asia/Kolkata"}}


def test_roles_lifecycle_and_pagination(make_account: MakeAccount) -> None:
    account = make_account()
    role = account.call("POST", "/roles", json={"name": "Auditor", "permissions": ["audit.read"]})
    assert role.status_code == 201
    listed = [r["name"] for r in account.call("GET", "/roles").json()]
    assert (listed[0], listed[-1]) == ("Organization Owner", "Auditor")
    assert account.call("DELETE", f"/roles/{role.json()['id']}").status_code == 204
    assert account.call("DELETE", f"/roles/{role_ids(account)['employee']}").status_code == 409
    page = account.call("GET", "/audit-logs", params={"page": 2, "page_size": 1}).json()
    assert (len(page["items"]), page["total"]) == (1, 3)
    assert account.call("GET", "/audit-logs", params={"page_size": 1000}).status_code == 422


def test_create_second_organization_and_limit(make_account: MakeAccount) -> None:
    account = make_account()
    for i in range(9):
        assert account.call("POST", "/organizations", json={"name": f"Org {i}"}).status_code == 201
    over = account.call("POST", "/organizations", json={"name": "One more"})
    assert over.status_code == 409
    assert account.call("GET", "/organizations").json()["total"] == 10
