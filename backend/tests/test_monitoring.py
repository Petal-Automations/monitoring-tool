import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import Engine, text
from sqlalchemy.exc import DBAPIError

from tests.conftest import Account
from tests.test_devices import Agent, link
from tests.test_employees import MakeAccount, MakeClient, Org, org  # noqa: F401
from tests.test_structure import create

ON = {"record_activity": True, "record_applications": True, "record_websites": True}
ALL_WEEK = [{"weekday": d, "start_time": "09:00", "end_time": "18:00"} for d in range(7)]


def default_policy(account: Account) -> Any:
    return next(p for p in account.call("GET", "/policies").json() if p["is_default"])


def change(account: Account, policy: Any, **fields: Any) -> Any:
    response = account.call("PATCH", f"/policies/{policy['id']}", json=fields)
    assert response.status_code == 200, response.text
    return response.json()


def allow_everything(account: Account) -> Any:
    return change(account, default_policy(account), **ON, only_scheduled_hours=False)


def policy_of(agent: Agent) -> Any:
    response = agent.call("policy", method="GET")
    assert response.status_code == 200, response.text
    return response.json()


def accept(agent: Agent) -> None:
    body = {"notice_version": policy_of(agent)["notice_version"]}
    assert agent.call("notice", body).json()["accepted"] is True


def span(kind: str, start: datetime, minutes: float, **more: Any) -> dict[str, Any]:
    return {
        "id": str(uuid.uuid4()),
        "kind": kind,
        "started_at": start.isoformat(),
        "ended_at": (start + timedelta(minutes=minutes)).isoformat(),
        **more,
    }


def send(agent: Agent, activity: Any = (), usage: Any = (), ahead: timedelta = timedelta()) -> Any:
    sent_at = (datetime.now(UTC) + ahead).isoformat()
    body = {"sent_at": sent_at, "activity": list(activity), "usage": list(usage)}
    return agent.call("activity", body)


def ago(**kwargs: float) -> datetime:
    return datetime.now(UTC) - timedelta(**kwargs)


def yesterday(clock: str) -> datetime:
    day = datetime.now(UTC).date() - timedelta(days=1)
    return datetime.fromisoformat(f"{day}T{clock}:00+00:00")


def test_nothing_is_recorded_until_it_is_turned_on_and_accepted(
    org: Org,  # noqa: F811
    new_client: MakeClient,
) -> None:
    agent = link(new_client, org.owner, org.employee("Ravi Kumar"))
    spans = [span("active", ago(minutes=30), 5)]
    usage = [span("application", ago(minutes=30), 5, name="Excel")]
    before = policy_of(agent)
    assert (before["record_activity"], before["accepted"]) == (False, True)
    assert send(agent, spans, usage).json() == {"stored": 0, "ignored": 2}

    allow_everything(org.owner)
    after = policy_of(agent)
    assert (after["record_activity"], after["accepted"]) == (True, False)
    assert any("domain" in line for line in after["data_collected"])
    assert send(agent, spans, usage).json() == {"stored": 0, "ignored": 2}
    agent.beat()
    computer = org.owner.call("GET", "/devices").json()["items"][0]
    assert computer["issues"] == ["notice_waiting"]

    stale = agent.call("notice", {"notice_version": before["notice_version"]})
    assert stale.status_code == 409
    accept(agent)
    assert org.owner.call("GET", "/devices").json()["items"][0]["issues"] == []
    assert send(agent, spans, usage).json() == {"stored": 2, "ignored": 0}
    assert send(agent, spans, usage).json() == {"stored": 0, "ignored": 2}
    log = org.owner.call("GET", "/audit-logs?page_size=100").json()["items"]
    assert "device.notice_accepted" in {entry["action"] for entry in log}


def test_policy_limits_what_is_stored(org: Org, new_client: MakeClient) -> None:  # noqa: F811
    policy = allow_everything(org.owner)
    agent = link(new_client, org.owner, org.employee("Ravi Kumar"))
    change(org.owner, policy, excluded_websites=["Bank.example"])
    names = ["bank.example", "www.bank.example", "notbank.example"]
    sites = [span("website", ago(minutes=30), 1, name=name) for name in names]
    assert send(agent, usage=sites).json() == {"stored": 1, "ignored": 2}

    # Turning something off works at once, also for an agent that has not noticed.
    change(org.owner, policy, record_websites=False)
    more = [span("website", ago(minutes=20), 1, name="news.example")]
    assert send(agent, usage=more).json()["stored"] == 0
    used = org.owner.call("GET", f"/activity/websites?first_day={day(-1)}&last_day={day(1)}").json()
    assert [u["name"] for u in used] == ["notbank.example"]


def day(offset: int = 0) -> date:
    return datetime.now(UTC).date() + timedelta(days=offset)


@pytest.mark.parametrize(
    "bad",
    [
        {"name": "https://shop.example/cart?user=ravi"},
        {"name": "shop.example/cart"},
        {"title": "Inbox"},
        {"ended_at": "2020-01-01T00:00:00Z"},
        {"started_at": "2020-01-01T00:00:00Z"},
        {"kind": "keystrokes"},
    ],
)
def test_more_than_a_domain_is_refused(
    org: Org,  # noqa: F811
    new_client: MakeClient,
    bad: dict[str, Any],
) -> None:
    allow_everything(org.owner)
    agent = link(new_client, org.owner, org.employee("Ravi Kumar"))
    good = span("website", ago(minutes=9), 1, name="shop.example")
    assert send(agent, usage=[{**good, **bad}]).status_code == 422


def test_own_policy_wins_over_team_and_default(
    org: Org,  # noqa: F811
    new_client: MakeClient,
) -> None:
    team = create(org.owner, "/teams", name="Tier 1")["id"]
    person = org.employee("Ravi Kumar", team_id=team)
    agent = link(new_client, org.owner, person)
    for_team = create(org.owner, "/policies", name="Team", record_activity=True)
    personal = create(
        org.owner, "/policies", name="Own", record_activity=True, idle_after_minutes=9
    )

    def assign(policy: Any, **targets: Any) -> Any:
        return org.owner.call("POST", f"/policies/{policy['id']}/assign", json=targets)

    version = agent.beat().json()["policy_version"]
    assert assign(for_team, team_ids=[team]).json()["teams"][0]["name"] == "Tier 1"
    assert policy_of(agent)["idle_after_seconds"] == 300
    assert agent.beat().json()["policy_version"] != version
    assert assign(personal, employee_ids=[person["id"]]).status_code == 200
    assert policy_of(agent)["idle_after_seconds"] == 540

    # Assigning somewhere else moves the person, and deleting the policy falls back to the team.
    assign(for_team, team_ids=[team], employee_ids=[person["id"]])
    assert org.owner.call("GET", f"/policies/{personal['id']}").json()["employees"] == []
    org.owner.call("DELETE", f"/policies/{for_team['id']}")
    assert policy_of(agent)["record_activity"] is False
    default = default_policy(org.owner)
    assert org.owner.call("DELETE", f"/policies/{default['id']}").status_code == 409


def test_policy_input_and_access(
    org: Org,  # noqa: F811
    make_account: MakeAccount,
) -> None:
    owner = org.owner
    bad = {"name": "X", "record_websites": True}
    assert owner.call("POST", "/policies", json=bad).status_code == 422
    for field, value in (
        ("excluded_websites", ["https://bank.example"]),
        ("excluded_applications", ["C:\\tools\\keepass.exe"]),
        ("idle_after_minutes", 0),
    ):
        body = {"name": "X", "record_activity": True, field: value}
        assert owner.call("POST", "/policies", json=body).status_code == 422, field
    stranger = make_account(org="Other")
    foreign = create(stranger, "/employees", full_name="Fo Reign", work_email="f@example.com")
    default = default_policy(owner)
    path = f"/policies/{default['id']}/assign"
    assert owner.call("POST", path, json={"employee_ids": [foreign["id"]]}).status_code == 422

    hr = org.join(org.employee("Hana Ray"), "hr_manager")
    assert hr.call("GET", "/policies").status_code == 200
    assert hr.call("PATCH", f"/policies/{default['id']}", json=ON).status_code == 403


def test_windows_follow_schedule_holidays_and_leave(
    org: Org,  # noqa: F811
    new_client: MakeClient,
) -> None:
    schedule = org.owner.call("GET", "/schedules").json()[0]
    org.owner.call("PATCH", f"/schedules/{schedule['id']}", json={"days": ALL_WEEK})
    person = org.employee("Ravi Kumar")
    agent = link(new_client, org.owner, person)

    def days() -> set[date]:
        starts = [datetime.fromisoformat(w["start"]) for w in policy_of(agent)["windows"]]
        assert all(start.strftime("%H:%M") == "09:00" for start in starts)
        return {start.date() for start in starts}

    assert {day(1), day(2), day(3), day(4)} <= days()
    version = agent.beat().json()["policy_version"]
    create(org.owner, "/holidays", name="Festival", day=str(day(2)))
    create(
        org.owner, "/leave", employee_id=person["id"], first_day=str(day(3)), last_day=str(day(4))
    )
    assert not {day(2), day(3), day(4)} & days()
    assert day(1) in days()
    assert agent.beat().json()["policy_version"] != version

    change(org.owner, default_policy(org.owner), only_scheduled_hours=False)
    window = policy_of(agent)["windows"][0]
    assert datetime.fromisoformat(window["end"]) > ago(days=-7)


def working_day(agent: Agent) -> None:
    """09:30 to 18:00 with an hour of break, 20 idle minutes and a lost connection."""
    hour = timedelta(hours=1)
    begin = yesterday("09:30")
    lunch = begin + 3 * hour + timedelta(minutes=30)
    pieces = [
        span("active", begin, 60),
        span("active", begin + hour, 60),
        span("idle", begin + 2 * hour, 20),
        span("active", begin + 2 * hour + timedelta(minutes=20), 60),
        span("break", lunch, 60),
        *(span("active", lunch + hour + i * hour, 60) for i in range(4)),
    ]
    # The second half arrives first, as it does after a lost connection.
    assert send(agent, pieces[5:]).json()["stored"] == len(pieces[5:])
    assert send(agent, pieces[:5]).json()["stored"] == 5


def test_a_working_day_becomes_attendance(
    org: Org,  # noqa: F811
    new_client: MakeClient,
) -> None:
    schedule = org.owner.call("GET", "/schedules").json()[0]
    org.owner.call("PATCH", f"/schedules/{schedule['id']}", json={"days": ALL_WEEK})
    allow_everything(org.owner)
    person = org.employee("Ravi Kumar")
    org.employee("Leela Nair", hired_on=str(day(-1)))
    org.employee("New Person")
    working_day(link(new_client, org.owner, person))

    listed = org.owner.call("GET", f"/attendance?day={day(-1)}").json()["items"]
    absent, new, present = listed
    # Someone who was added today was not absent yesterday.
    assert (new["status"], new["planned_seconds"]) == ("day_off", 0)
    assert (absent["employee_name"], absent["status"]) == ("Leela Nair", "absent")
    assert present["status"] == "present"
    assert datetime.fromisoformat(present["first_in"]) == yesterday("09:30")
    assert datetime.fromisoformat(present["last_out"]) == yesterday("18:00")
    assert present["attendance_seconds"] == 8.5 * 3600
    assert (present["active_seconds"], present["idle_seconds"], present["break_seconds"]) == (
        7 * 3600,
        1200,
        3600,
    )
    assert present["late_seconds"] == 1800
    summary = org.owner.call("GET", f"/attendance/summary?day={day(-1)}").json()
    assert (summary["present"], summary["late"], summary["absent"]) == (1, 1, 1)

    timeline = org.owner.call(
        "GET", f"/activity/timeline?employee_id={person['id']}&day={day(-1)}"
    ).json()
    kinds = [entry["kind"] for entry in timeline["activity"]]
    assert kinds == ["active", "idle", "active", "break", "active"]


def test_parallel_uploads_from_two_computers(
    org: Org,  # noqa: F811
    new_client: MakeClient,
) -> None:
    from concurrent.futures import ThreadPoolExecutor

    allow_everything(org.owner)
    person = org.employee("Ravi Kumar")
    agents = [link(new_client, org.owner, person) for _ in range(2)]
    starts = [yesterday("10:00") + timedelta(minutes=2 * i) for i in range(60)]

    def upload(i: int) -> int:
        return int(send(agents[i % 2], [span("active", starts[i], 2)]).status_code)

    with ThreadPoolExecutor(6) as pool:
        assert set(pool.map(upload, range(60))) == {200}
    entry = org.owner.call("GET", f"/attendance?day={day(-1)}").json()["items"][0]
    assert entry["active_seconds"] == 7200


def test_adjustment_keeps_the_measured_data(
    org: Org,  # noqa: F811
    new_client: MakeClient,
    app_engine: Engine,
) -> None:
    allow_everything(org.owner)
    person = org.employee("Ravi Kumar")
    working_day(link(new_client, org.owner, person))
    body = {
        "employee_id": person["id"],
        "day": str(day(-1)),
        "first_in": yesterday("09:00").isoformat(),
        "last_out": yesterday("18:00").isoformat(),
        "reason": "Client visit in the morning",
    }
    entry = org.owner.call("POST", "/attendance/adjustments", json=body).json()
    assert (entry["attendance_seconds"], entry["late_seconds"]) == (9 * 3600, 0)
    assert entry["active_seconds"] == 7 * 3600
    assert entry["adjustment_reason"] == "Client visit in the morning"

    for wrong in (
        {"first_in": yesterday("18:30").isoformat()},
        {"last_out": (datetime.now(UTC) + timedelta(days=2)).isoformat()},
        {"day": str(day(-9))},
        {"reason": " "},
    ):
        response = org.owner.call("POST", "/attendance/adjustments", json={**body, **wrong})
        assert response.status_code == 422, wrong
    with app_engine.connect() as conn, pytest.raises(DBAPIError, match="permission denied"):
        conn.execute(text("UPDATE activity_spans SET ended_at = now()"))


def test_leave_and_holidays(org: Org) -> None:  # noqa: F811
    schedule = org.owner.call("GET", "/schedules").json()[0]
    org.owner.call("PATCH", f"/schedules/{schedule['id']}", json={"days": ALL_WEEK})
    person = org.employee("Ravi Kumar", hired_on=str(day(-4)))
    body = {"employee_id": person["id"], "first_day": str(day(-1)), "last_day": str(day(1))}
    leave = create(org.owner, "/leave", **body)
    assert org.owner.call("POST", "/leave", json=body).status_code == 409
    create(org.owner, "/holidays", name="Festival", day=str(day(-2)))

    path = f"/attendance/{person['id']}?first_day={day(-5)}&last_day={day(1)}"
    statuses = [d["status"] for d in org.owner.call("GET", path).json()]
    assert statuses == ["leave", "leave", "leave", "holiday", "absent", "absent", "day_off"]
    assert org.owner.call("DELETE", f"/leave/{leave['id']}").status_code == 204
    assert org.owner.call("GET", path).json()[0]["status"] == "expected"
    too_long = f"/attendance/{person['id']}?first_day={day(-200)}&last_day={day()}"
    assert org.owner.call("GET", too_long).status_code == 422


def test_leads_see_their_team_and_employees_see_themselves(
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
    leave = create(
        org.owner, "/leave", employee_id=outside["id"], first_day=str(day()), last_day=str(day())
    )

    lead = org.join(lead_record, "team_manager")
    today = f"first_day={day(-2)}&last_day={day()}"
    listed = lead.call("GET", f"/attendance?day={day(-1)}").json()["items"]
    assert [entry["employee_name"] for entry in listed] == ["Ravi Kumar"]
    assert lead.call("GET", f"/attendance/summary?day={day(-1)}").json()["present"] == 1
    sites = lead.call("GET", f"/activity/websites?{today}").json()
    assert [site["name"] for site in sites] == ["inside.example"]
    assert lead.call("GET", f"/leave?{today}").json()["total"] == 0
    for path in (
        f"/attendance/{outside['id']}?{today}",
        f"/activity/timeline?employee_id={outside['id']}&day={day(-1)}",
    ):
        assert lead.call("GET", path).status_code == 404
    assert lead.call("DELETE", f"/leave/{leave['id']}").status_code == 403

    own = org.join(inside)
    assert own.call("GET", f"/attendance?day={day()}").status_code == 403
    mine = own.call("GET", f"/employee/attendance?{today}").json()
    assert mine[1]["active_seconds"] == 7 * 3600
    shown = own.call("GET", f"/employee/activity?day={day(-1)}").json()
    assert shown["usage"][0]["name"] == "inside.example"
    status = own.call("GET", "/employee/monitoring-status").json()
    assert any("domain" in line for line in status["data_collected"])


def test_wrong_clock_is_corrected(org: Org, new_client: MakeClient) -> None:  # noqa: F811
    allow_everything(org.owner)
    agent = link(new_client, org.owner, org.employee("Ravi Kumar"))
    ahead = timedelta(days=3)
    send(agent, [span("active", yesterday("10:00") + ahead, 30)], ahead=ahead)
    entry = org.owner.call("GET", f"/attendance?day={day(-1)}").json()["items"][0]
    first = datetime.fromisoformat(entry["first_in"])
    assert abs(first - yesterday("10:00")) < timedelta(seconds=20)


@pytest.mark.parametrize("moment", ["0001-01-01T00:00:00Z", "9999-12-31T23:59:59Z"])
def test_no_clock_breaks_the_heartbeat_while_recording(
    org: Org,  # noqa: F811
    new_client: MakeClient,
    moment: str,
) -> None:
    allow_everything(org.owner)
    agent = link(new_client, org.owner, org.employee("Ravi Kumar"))
    seen = {"activity": "active", "since": ago(minutes=1).isoformat()}
    assert agent.beat(sent_at=moment, now=seen).status_code == 200
    assert agent.beat(sent_at=moment, now={**seen, "since": moment}).status_code == 422
