from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from tests.conftest import PASSWORD, Account, Mailbox, login, register
from tests.test_structure import create
from tests.test_tenancy import role_ids

MakeAccount = Callable[..., Account]
MakeClient = Callable[[], TestClient]
OTHER_PASSWORD = "Entirely-New-Phrase-77"


class Org:
    """An organization with helpers to bring people in through real invitations."""

    def __init__(self, owner: Account, mailbox: Mailbox, new_client: MakeClient) -> None:
        self.owner = owner
        self.mailbox = mailbox
        self.new_client = new_client
        self.roles = role_ids(owner)

    def employee(self, name: str, **fields: Any) -> Any:
        address = f"{name.lower().replace(' ', '.')}@example.com"
        return create(self.owner, "/employees", full_name=name, work_email=address, **fields)

    def invite(self, employee: Any, role: str = "employee", by: Account | None = None) -> Any:
        body = {"employee_id": employee["id"], "role_id": self.roles[role]}
        return (by or self.owner).call("POST", "/employees/invitations", json=body)

    def join(self, employee: Any, role: str = "employee") -> Account:
        assert self.invite(employee, role).status_code == 201
        client = self.new_client()
        address = employee["work_email"]
        body = {"token": self.mailbox.last_token(address), "password": PASSWORD}
        accepted = client.post("/api/v1/invitations/accept", json=body)
        assert accepted.status_code == 200, accepted.text
        token = login(client, address).json()["access_token"]
        return Account(client, address, token, self.owner.org_id)


@pytest.fixture
def org(make_account: MakeAccount, mailbox: Mailbox, new_client: MakeClient) -> Org:
    return Org(make_account(), mailbox, new_client)


def names(account: Account, **params: Any) -> list[str]:
    response = account.call("GET", "/employees", params=params)
    assert response.status_code == 200, response.text
    return [e["full_name"] for e in response.json()["items"]]


def test_employee_crud(org: Org) -> None:
    team = create(org.owner, "/teams", name="Tier 1")["id"]
    person = org.employee("Ravi Kumar", employee_code="E-7", team_id=team, hired_on="2026-01-05")
    assert (person["team_name"], person["access"]) == ("Tier 1", "none")
    url = f"/employees/{person['id']}"
    duplicate = {"full_name": "Someone", "work_email": "RAVI.kumar@example.com"}
    assert org.owner.call("POST", "/employees", json=duplicate).status_code == 409

    patched = org.owner.call("PATCH", url, json={"job_title": "Agent", "team_id": None}).json()
    assert (patched["job_title"], patched["team_id"]) == ("Agent", None)
    assert org.owner.call("PATCH", url, json={"full_name": None}).status_code == 422
    assert org.owner.call("PATCH", url, json={"user_id": "x"}).status_code == 422

    log = org.owner.call("GET", "/audit-logs", params={"action": "employee.updated"}).json()
    assert log["items"][0]["details"] == {"fields": ["job_title", "team_id"]}


def test_list_filters_and_sorting(org: Org) -> None:
    team = create(org.owner, "/teams", name="Tier 1")["id"]
    org.employee("Asha", team_id=team, hired_on="2025-01-01")
    org.employee("Bala", employee_code="B_1", hired_on="2026-01-01")
    org.employee("Chitra")
    assert names(org.owner) == ["Asha", "Bala", "Chitra"]
    assert names(org.owner, sort="-hired_on") == ["Bala", "Asha", "Chitra"]
    assert names(org.owner, team_id=team) == ["Asha"]
    assert names(org.owner, search="b_1") == ["Bala"]
    assert names(org.owner, search="%") == []
    assert names(org.owner, page=2, page_size=2) == ["Chitra"]
    assert org.owner.call("GET", "/employees", params={"sort": "user_id"}).status_code == 422


def test_team_leads_see_only_their_teams(org: Org) -> None:
    lead_row = org.employee("Lead One")
    mine = create(org.owner, "/teams", name="Mine", lead_ids=[lead_row["id"]])["id"]
    other = create(org.owner, "/teams", name="Other")["id"]
    inside = org.employee("In Side", team_id=mine)
    outside = org.employee("Out Side", team_id=other)
    lead = org.join(lead_row, "team_manager")

    assert names(lead) == ["In Side"]
    assert names(lead, search="Out") == []
    assert names(lead, team_id=other) == []
    assert lead.call("GET", f"/employees/{inside['id']}").status_code == 200
    assert lead.call("GET", f"/employees/{outside['id']}").status_code == 404
    assert lead.call("GET", "/members").status_code == 403
    assert org.invite(outside, by=lead).status_code == 403
    assert lead.call("PATCH", f"/employees/{inside['id']}", json={}).status_code == 403
    grab = {"lead_ids": [lead_row["id"]]}
    assert lead.call("PATCH", f"/teams/{other}", json=grab).status_code == 403

    org.owner.call("PATCH", f"/teams/{mine}", json={"lead_ids": []})
    assert names(lead) == []


def test_partial_managers_cannot_widen_their_view(org: Org) -> None:
    """employees.manage or structure.manage alone must not become access to every team."""
    role = create(
        org.owner,
        "/roles",
        name="Partial",
        permissions=["organization.read", "employees.read", "employees.manage", "structure.manage"],
    )
    org.roles["partial"] = role["id"]
    row = org.employee("Part Ial")
    team = create(org.owner, "/teams", name="Mine", lead_ids=[row["id"]])["id"]
    other = create(org.owner, "/teams", name="Other")["id"]
    victim = org.employee("Out Side", team_id=other)
    partial = org.join(row, "partial")
    move = {"team_id": team}
    assert partial.call("PATCH", f"/employees/{victim['id']}", json=move).status_code == 403
    lead = {"lead_ids": [row["id"]]}
    assert partial.call("PATCH", f"/teams/{other}", json=lead).status_code == 403
    assert names(partial) == []


def test_invitation_creates_a_verified_account(
    org: Org, new_client: MakeClient, owner_engine: Engine
) -> None:
    person = org.employee("Ravi Kumar")
    invited = org.invite(person)
    assert invited.status_code == 201
    assert "token" not in invited.text
    assert org.owner.call("GET", f"/employees/{person['id']}").json()["access"] == "invited"

    token = org.mailbox.last_token(person["work_email"])
    client = new_client()
    preview = client.post("/api/v1/invitations/preview", json={"token": token}).json()
    assert preview == {
        "organization_name": "Acme Works",
        "email": "ravi.kumar@example.com",
        "full_name": "Ravi Kumar",
        "has_account": False,
    }
    accept = "/api/v1/invitations/accept"
    assert client.post(accept, json={"token": token}).status_code == 422
    body = {"token": token, "password": PASSWORD}
    assert client.post(accept, json=body).status_code == 200
    assert client.post(accept, json=body).status_code == 400  # single use
    with owner_engine.connect() as conn:
        assert token not in set(conn.scalars(text("SELECT token_hash FROM employee_invitations")))

    access = login(client, person["work_email"]).json()["access_token"]
    me = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {access}"}).json()
    membership = me["memberships"][0]
    assert (membership["role_key"], membership["employee_id"]) == ("employee", person["id"])
    assert org.invite(person).status_code == 409


def test_existing_account_joins_with_its_own_password(org: Org, make_account: MakeAccount) -> None:
    other = make_account("ravi.kumar@example.com", org="Elsewhere")
    person = org.employee("Ravi Kumar")
    org.invite(person)
    token = org.mailbox.last_token(other.email)
    preview = other.client.post("/api/v1/invitations/preview", json={"token": token}).json()
    assert preview["has_account"] is True
    body = {"token": token, "password": OTHER_PASSWORD}
    assert other.client.post("/api/v1/invitations/accept", json=body).status_code == 200
    # The link must not change the password of an account that is already verified.
    assert login(other.client, other.email, OTHER_PASSWORD).status_code == 401
    assert login(other.client, other.email).status_code == 200
    me = other.call("GET", "/auth/me").json()
    assert {m["organization_name"] for m in me["memberships"]} == {"Acme Works", "Elsewhere"}


def test_invitation_overrides_an_unverified_squatter(org: Org, new_client: MakeClient) -> None:
    """Someone registers the victim's address first and waits for the invitation."""
    person = org.employee("Ravi Kumar")
    attacker = new_client()
    register(attacker, person["work_email"], org="Trap")
    org.invite(person)
    body = {
        "token": org.mailbox.last_token(person["work_email"]),
        "password": OTHER_PASSWORD,
    }
    victim = new_client()
    assert victim.post("/api/v1/invitations/accept", json=body).status_code == 200
    assert login(attacker, person["work_email"], PASSWORD).status_code == 401
    assert login(victim, person["work_email"], OTHER_PASSWORD).status_code == 200


def test_dead_invitations(org: Org, owner_engine: Engine, make_account: MakeAccount) -> None:
    accept = "/api/v1/invitations/accept"
    client = org.new_client()
    person = org.employee("Ravi Kumar")
    address = person["work_email"]

    def status_of(token: str) -> int:
        body = {"token": token, "password": PASSWORD}
        return int(client.post(accept, json=body).status_code)

    org.invite(person)
    replaced = org.mailbox.last_token(address)
    org.invite(person)
    assert status_of(replaced) == 400

    current = org.mailbox.last_token(address)
    _, _, secret = current.partition(".")
    assert status_of(f"{make_account().org_id}.{secret}") == 400
    assert status_of(f"not-a-uuid.{secret}") == 400

    org.owner.call("PATCH", f"/employees/{person['id']}", json={"work_email": "new@example.com"})
    assert status_of(current) == 400

    org.invite(person)
    latest = org.mailbox.last_token("new@example.com")
    with owner_engine.begin() as conn:
        conn.execute(
            text("UPDATE employee_invitations SET expires_at = now() - interval '1 second'")
        )
    assert status_of(latest) == 400
    shown = org.owner.call("GET", f"/employees/{person['id']}").json()
    assert shown["access"] == "invitation_expired"

    org.invite(person)
    final = org.mailbox.last_token("new@example.com")
    assert org.owner.call("DELETE", f"/employees/{person['id']}").status_code == 204
    assert status_of(final) == 400


def test_nobody_invites_above_their_own_access(org: Org) -> None:
    hr = org.join(org.employee("Hema Rao"), "hr_manager")
    person = org.employee("Ravi Kumar")
    assert org.invite(person, "admin", by=hr).status_code == 403
    assert org.invite(person, "owner", by=hr).status_code == 403
    assert org.invite(person, "employee", by=hr).status_code == 201
    admin = org.join(org.employee("Adam In"), "admin")
    assert org.invite(person, "owner", by=admin).status_code == 403


def test_deactivation_ends_access_and_can_be_reversed(org: Org) -> None:
    row = org.employee("Ravi Kumar")
    person = org.join(row)
    assert person.call("GET", "/employee/dashboard").status_code == 200
    assert org.owner.call("DELETE", f"/employees/{row['id']}").status_code == 204
    assert person.call("GET", "/employee/dashboard").status_code == 404
    assert names(org.owner) == []
    assert names(org.owner, status="inactive") == ["Ravi Kumar"]
    assert org.invite(row).status_code == 409
    back = org.owner.call("PATCH", f"/employees/{row['id']}", json={"status": "active"}).json()
    assert (back["status"], back["access"]) == ("active", "none")
    assert org.invite(row).status_code == 201


def test_hr_cannot_deactivate_an_admin(org: Org) -> None:
    hr = org.join(org.employee("Hema Rao"), "hr_manager")
    admin_row = org.employee("Adam In")
    admin = org.join(admin_row, "admin")
    assert hr.call("DELETE", f"/employees/{admin_row['id']}").status_code == 403
    assert admin.call("GET", "/members").status_code == 200


def test_removed_member_can_be_invited_again(org: Org) -> None:
    row = org.employee("Ravi Kumar")
    org.join(row)
    membership = next(
        m["id"]
        for m in org.owner.call("GET", "/members").json()["items"]
        if m["email"] == row["work_email"]
    )
    assert org.owner.call("DELETE", f"/members/{membership}").status_code == 204
    assert org.owner.call("GET", f"/employees/{row['id']}").json()["access"] == "none"
    assert org.invite(row).status_code == 201


def test_employee_portal_shows_only_own_record(org: Org) -> None:
    lead = org.employee("Lead One")
    team = create(org.owner, "/teams", name="Tier 1", lead_ids=[lead["id"]])["id"]
    place = create(org.owner, "/locations", name="Auckland", timezone="Pacific/Auckland")["id"]
    night = [
        {"weekday": d, "start_time": "22:00", "end_time": "06:00", "break_minutes": 30}
        for d in range(7)
    ]
    schedule = create(org.owner, "/schedules", name="Night", days=night)["id"]
    create(org.owner, "/holidays", day="2099-01-01", name="Far away")
    chennai = create(org.owner, "/locations", name="Chennai", timezone="Asia/Kolkata")["id"]
    create(org.owner, "/holidays", day="2099-01-02", name="Elsewhere", location_id=chennai)
    settings = f"/organizations/{org.owner.org_id}/settings"
    org.owner.call("PATCH", settings, json={"privacy_contact_email": "privacy@example.com"})
    person = org.join(
        org.employee("Ravi Kumar", team_id=team, location_id=place, schedule_id=schedule)
    )

    mine = person.call("GET", "/employee/dashboard").json()
    assert (mine["team_name"], mine["team_leads"]) == ("Tier 1", ["Lead One"])
    assert (mine["timezone"], mine["schedule_name"]) == ("Pacific/Auckland", "Night")
    assert mine["today_hours"]["start_time"] == "22:00:00"
    assert [h["name"] for h in mine["upcoming_holidays"]] == ["Far away"]
    status = person.call("GET", "/employee/monitoring-status").json()
    assert status["monitoring_active"] is False
    assert status["privacy_contact_email"] == "privacy@example.com"

    for path in ("/employees", f"/employees/{lead['id']}", "/members", "/audit-logs"):
        assert person.call("GET", path).status_code == 403, path
    missing = org.owner.call("GET", "/employee/dashboard")
    assert missing.json()["error"]["code"] == "no_employee_record"


def test_today_follows_the_employee_time_zone(org: Org, monkeypatch: pytest.MonkeyPatch) -> None:
    place = create(org.owner, "/locations", name="Auckland", timezone="Pacific/Auckland")["id"]
    create(org.owner, "/holidays", day="2026-12-25", name="Christmas")
    person = org.join(org.employee("Ravi Kumar", location_id=place))

    class Clock(datetime):
        @classmethod
        def now(cls, tz: Any = None) -> datetime:
            return datetime(2026, 12, 24, 18, tzinfo=UTC)  # already the 25th in Auckland

    monkeypatch.setattr("app.employees.router.datetime", Clock)
    mine = person.call("GET", "/employee/dashboard").json()
    assert (mine["today"], mine["today_holiday"]) == ("2026-12-25", "Christmas")
