from datetime import timedelta
from typing import Any

import pytest

from app.analytics import service
from tests.conftest import Account
from tests.test_devices import link
from tests.test_employees import MakeAccount, MakeClient, Org, org  # noqa: F401
from tests.test_monitoring import (
    ALL_WEEK,
    allow_everything,
    day,
    send,
    span,
    working_day,
    yesterday,
)
from tests.test_structure import create

HOUR = 3600


def get(account: Account, path: str, **query: Any) -> Any:
    query = {"first_day": str(day(-1)), "last_day": str(day(-1)), **query}
    response = account.call("GET", f"/analytics/{path}", params=query)
    assert response.status_code == 200, response.text
    return response.json()


def every_day(org: Org, end: str = "18:00") -> None:  # noqa: F811
    schedule = org.owner.call("GET", "/schedules").json()[0]
    days = [{**d, "end_time": end, "break_minutes": 60} for d in ALL_WEEK]
    changed = org.owner.call("PATCH", f"/schedules/{schedule['id']}", json={"days": days})
    assert changed.status_code == 200, changed.text


def category(account: Account, name: str) -> str:
    listed = account.call("GET", "/categories").json()
    return str(next(c["id"] for c in listed if c["name"] == name))


def assign(account: Account, kind: str, name: str, category_id: str | None) -> int:
    body = {"kind": kind, "name": name, "category_id": category_id}
    return int(account.call("POST", "/categories/rules", json=body).status_code)


def test_attendance_over_a_range(org: Org, new_client: MakeClient) -> None:  # noqa: F811
    every_day(org, end="16:00")
    allow_everything(org.owner)
    team = create(org.owner, "/teams", name="Tier 1")["id"]
    ravi = org.employee("Ravi Kumar", team_id=team, hired_on=str(day(-90)))
    leela = org.employee("Leela Nair", hired_on=str(day(-90)))
    working_day(link(new_client, org.owner, ravi))

    found = get(org.owner, "attendance", first_day=str(day(-2)))
    assert found["people"] == 2
    total = found["total"]
    worked, planned = 7 * HOUR + 1200, 6 * HOUR
    assert (total["present_days"], total["absent_days"], total["late_days"]) == (1, 3, 1)
    assert (total["worked_seconds"], total["planned_seconds"]) == (worked, 4 * planned)
    assert total["overtime_seconds"] == worked - planned
    assert found["previous"]["absent_days"] == 4
    assert [p["metrics"]["present_days"] for p in found["periods"]] == [0, 1]
    month = get(org.owner, "attendance", first_day=str(day(-40)), interval="month")
    assert month["periods"][0]["first_day"] == str(day(-40))
    assert month["periods"][-1]["last_day"] == str(day(-1))
    assert sum(p["metrics"]["present_days"] for p in month["periods"]) == 1

    people = get(org.owner, "groups", by="employee")
    assert [p["name"] for p in people] == ["Leela Nair", "Ravi Kumar"]
    teams = get(org.owner, "groups", by="team")
    assert [(t["name"], t["people"]) for t in teams] == [("Tier 1", 1), (None, 1)]
    assert teams[0]["metrics"]["active_seconds"] == 7 * HOUR

    # Someone who leaves stays in the numbers of the days before, and in no later ones.
    assert org.owner.call("DELETE", f"/employees/{ravi['id']}").status_code == 204
    assert get(org.owner, "attendance", first_day=str(day(-2))) == found
    later = get(org.owner, "groups", by="employee", first_day=str(day(1)), last_day=str(day(2)))
    assert [p["id"] for p in later] == [leela["id"]]
    again = org.owner.call("PATCH", f"/employees/{ravi['id']}", json={"status": "active"})
    assert again.status_code == 200, again.text
    later = get(org.owner, "groups", by="employee", first_day=str(day(1)), last_day=str(day(2)))
    assert len(later) == 2


def test_a_holiday_is_all_overtime_and_a_correction_counts(
    org: Org,  # noqa: F811
    new_client: MakeClient,
) -> None:
    every_day(org)
    allow_everything(org.owner)
    ravi = org.employee("Ravi Kumar")
    working_day(link(new_client, org.owner, ravi))
    holiday = create(org.owner, "/holidays", name="Festival", day=str(day(-1)))
    total = get(org.owner, "attendance")["total"]
    assert (total["planned_seconds"], total["overtime_seconds"]) == (0, total["worked_seconds"])
    org.owner.call("DELETE", f"/holidays/{holiday['id']}")

    body = {
        "employee_id": ravi["id"],
        "day": str(day(-1)),
        "first_in": yesterday("08:00").isoformat(),
        "last_out": yesterday("19:00").isoformat(),
        "reason": "Client visit",
    }
    assert org.owner.call("POST", "/attendance/adjustments", json=body).status_code < 300
    total = get(org.owner, "attendance")["total"]
    assert (total["worked_seconds"], total["overtime_seconds"]) == (10 * HOUR, 2 * HOUR)


def test_categories_follow_the_rules(org: Org, new_client: MakeClient) -> None:  # noqa: F811
    owner = org.owner
    allow_everything(owner)
    agent = link(new_client, owner, org.employee("Ravi Kumar"))
    start = yesterday("10:00")
    usage = [
        span("application", start, 30, name="Chrome"),
        span("website", start, 10, name="docs.example.com"),
        span("website", start + timedelta(minutes=10), 15, name="play.example.com"),
        span("application", start + timedelta(minutes=30), 20, name="Excel"),
    ]
    # In two parts, and one part twice, which changes nothing.
    for part in (usage[:2], usage[1:], usage[1:]):
        assert send(agent, usage=part).status_code == 200
    assert get(owner, "categories") == [
        {"category_id": None, "name": None, "rating": None, "seconds": 50 * 60}
    ]

    assert assign(owner, "website", "Example.com", category(owner, "Work-related")) == 204
    assert assign(owner, "website", "play.example.com", category(owner, "Entertainment")) == 204
    assert assign(owner, "application", "excel", category(owner, "Development")) == 204
    found = {c["name"]: c["seconds"] // 60 for c in get(owner, "categories")}
    # Five minutes of Chrome had no website, so they stay unclassified.
    assert found == {"Development": 20, "Entertainment": 15, "Work-related": 10, None: 5}

    sites = get(owner, "usage", kind="website")
    assert (sites["seconds"], sites["count"]) == (25 * 60, 2)
    assert sites["rows"][0]["name"] == "play.example.com"
    assert sites["rows"][0]["category_id"] == category(owner, "Entertainment")
    days = f"first_day={day(-1)}&last_day={day(-1)}"
    listed = owner.call("GET", f"/activity/applications?{days}").json()
    assert [(a["name"], a["seconds"]) for a in listed] == [("Chrome", 1800), ("Excel", 1200)]

    assert assign(owner, "website", "play.example.com", None) == 204
    found = {c["name"]: c["seconds"] // 60 for c in get(owner, "categories")}
    assert found["Work-related"] == 25
    deleted = owner.call("DELETE", f"/categories/{category(owner, 'Development')}")
    assert deleted.status_code == 204
    assert [r["name"] for r in owner.call("GET", "/categories/rules").json()] == ["example.com"]


def test_category_input_and_access(
    org: Org,  # noqa: F811
    make_account: MakeAccount,
) -> None:
    owner = org.owner
    assert len(owner.call("GET", "/categories").json()) == 7
    made = create(owner, "/categories", name="Research", rating="neutral")
    again = owner.call("POST", "/categories", json={"name": "Research", "rating": "work"})
    assert again.status_code == 409
    path = f"/categories/{made['id']}"
    assert owner.call("PATCH", path, json={"rating": "good"}).status_code == 422
    assert owner.call("PATCH", path, json={"name": "Design"}).status_code == 409
    assert owner.call("PATCH", path, json={"rating": "work"}).json()["rating"] == "work"

    stranger = make_account(org="Other")
    assert stranger.call("PATCH", path, json={"rating": "work"}).status_code == 404
    assert stranger.call("DELETE", path).status_code == 404
    assert assign(stranger, "website", "a.example", made["id"]) == 404

    # A manager sees the categories but does not decide them.
    manager = org.join(org.employee("Mira Das"), "team_manager")
    assert len(manager.call("GET", "/categories").json()) == 8
    assert manager.call("PATCH", path, json={"rating": "other"}).status_code == 403
    assert assign(manager, "website", "a.example", made["id"]) == 403
    log = owner.call("GET", "/audit-logs?page_size=100").json()["items"]
    assert {"category.created", "category.updated"} <= {entry["action"] for entry in log}


def test_leads_get_numbers_of_their_teams_only(
    org: Org,  # noqa: F811
    new_client: MakeClient,
) -> None:
    allow_everything(org.owner)
    lead_record = org.employee("Leela Nair")
    team = create(org.owner, "/teams", name="Tier 1", lead_ids=[lead_record["id"]])["id"]
    inside = org.employee("Ravi Kumar", team_id=team)
    outside = org.employee("Outside Person")
    for person, site in ((inside, "inside.example"), (outside, "outside.example")):
        agent = link(new_client, org.owner, person)
        working_day(agent)
        send(agent, usage=[span("website", yesterday("10:00"), 5, name=site)])

    lead = org.join(lead_record, "team_manager")
    found = get(lead, "attendance")
    assert (found["people"], found["total"]["active_seconds"]) == (1, 7 * HOUR)
    assert [p["name"] for p in get(lead, "groups", by="employee")] == ["Ravi Kumar"]
    assert [r["name"] for r in get(lead, "usage", kind="website")["rows"]] == ["inside.example"]
    assert sum(c["seconds"] for c in get(lead, "categories")) == 300
    other = outside["id"]
    assert get(lead, "attendance", employee_id=other)["people"] == 0
    assert get(lead, "usage", kind="website", employee_id=other)["rows"] == []
    assert get(lead, "categories", employee_id=other) == []

    own = org.join(inside)
    query = {"first_day": str(day(-1)), "last_day": str(day(-1)), "by": "team", "kind": "website"}
    for path in ("attendance", "groups", "usage", "categories"):
        assert own.call("GET", f"/analytics/{path}", params=query).status_code == 403, path


def test_ranges_have_limits(org: Org, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    def status(first: int, last: int) -> int:
        path = f"/analytics/attendance?first_day={day(first)}&last_day={day(last)}"
        return int(org.owner.call("GET", path).status_code)

    assert status(-1, -2) == 422
    assert status(-400, 0) == 422
    assert status(-365, 0) == 200
    # The first possible day has no days before it.
    early = "/analytics/attendance?first_day=0001-01-01&last_day=0001-01-02"
    assert org.owner.call("GET", early).status_code == 422
    org.employee("Ravi Kumar")
    monkeypatch.setattr(service, "MAX_PERSON_DAYS", 10)
    assert status(-6, 0) == 422
    assert status(-4, 0) == 200
