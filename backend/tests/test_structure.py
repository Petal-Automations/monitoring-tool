import uuid
from collections.abc import Callable
from typing import Any

from sqlalchemy import Engine, text

from tests.conftest import Account

MakeAccount = Callable[..., Account]
NIGHT = {"weekday": 4, "start_time": "22:00", "end_time": "06:00", "break_minutes": 30}


def create(account: Account, path: str, **body: Any) -> Any:
    response = account.call("POST", path, json=body)
    assert response.status_code == 201, response.text
    return response.json()


def test_departments(make_account: MakeAccount) -> None:
    account = make_account()
    row = create(account, "/departments", name="Support")
    assert account.call("POST", "/departments", json={"name": "Support"}).status_code == 409
    renamed = account.call("PATCH", f"/departments/{row['id']}", json={"name": "Care"})
    assert renamed.json()["name"] == "Care"
    create(account, "/employees", full_name="A B", work_email="a@x.com", department_id=row["id"])
    assert account.call("GET", "/departments").json()[0]["employee_count"] == 1
    used = account.call("DELETE", f"/departments/{row['id']}")
    assert used.status_code == 409
    assert used.json()["error"]["code"] == "in_use"


def test_same_name_in_two_organizations(make_account: MakeAccount) -> None:
    for account in (make_account(), make_account()):
        create(account, "/departments", name="Support")


def test_references_to_another_tenant_are_refused(make_account: MakeAccount) -> None:
    mine, theirs = make_account(), make_account()
    department = create(theirs, "/departments", name="Secret")["id"]
    person = create(theirs, "/employees", full_name="T P", work_email="t@x.com")["id"]
    attempts: list[tuple[str, dict[str, Any]]] = [
        ("/teams", {"name": "T", "department_id": department}),
        ("/teams", {"name": "T", "lead_ids": [person]}),
        ("/employees", {"full_name": "M E", "work_email": "m@x.com", "department_id": department}),
    ]
    for path, body in attempts:
        response = mine.call("POST", path, json=body)
        assert response.status_code == 422, (path, response.text)
        assert response.json()["error"]["code"] == "unknown_reference"
    assert mine.call("GET", "/teams").json() == []  # the failed request left nothing behind
    assert mine.call("PATCH", f"/departments/{department}", json={"name": "X"}).status_code == 404


def test_default_schedule_and_changes(make_account: MakeAccount) -> None:
    account = make_account()
    standard = account.call("GET", "/schedules").json()[0]
    assert standard["is_default"] is True
    assert [d["weekday"] for d in standard["days"]] == [0, 1, 2, 3, 4]

    night = create(account, "/schedules", name="Night", days=[NIGHT])
    assert night["days"][0]["end_time"] == "06:00:00"
    url = f"/schedules/{night['id']}"
    assert account.call("DELETE", f"/schedules/{standard['id']}").status_code == 409
    assert account.call("PATCH", url, json={"is_default": False}).status_code == 422
    changed = account.call(
        "PATCH",
        url,
        json={"is_default": True, "days": [{**NIGHT, "weekday": 5}, {**NIGHT, "break_minutes": 0}]},
    ).json()
    assert [(d["weekday"], d["break_minutes"]) for d in changed["days"]] == [(4, 0), (5, 30)]
    defaults = [s["name"] for s in account.call("GET", "/schedules").json() if s["is_default"]]
    assert defaults == ["Night"]
    assert account.call("DELETE", f"/schedules/{standard['id']}").status_code == 204
    log = account.call("GET", "/audit-logs", params={"action": "schedule.updated"}).json()
    assert {"is_default", "days"} == set(log["items"][0]["details"])


def test_schedule_validation(make_account: MakeAccount) -> None:
    account = make_account()
    bad: list[list[dict[str, Any]]] = [
        [],
        [NIGHT, NIGHT],
        [{**NIGHT, "weekday": 7}],
        [{**NIGHT, "start_time": "22:00:30"}],
        [{**NIGHT, "start_time": "22:00+05:30"}],
        [{**NIGHT, "break_minutes": -1}],
    ]
    for days in bad:
        body = {"name": "Bad", "days": days}
        assert account.call("POST", "/schedules", json=body).status_code == 422, days


def test_holidays(make_account: MakeAccount) -> None:
    account = make_account()
    place = create(account, "/locations", name="Chennai", timezone="Asia/Kolkata")["id"]
    everywhere = {"day": "2027-01-26", "name": "Republic Day"}
    row = create(account, "/holidays", **everywhere)
    assert account.call("POST", "/holidays", json=everywhere).status_code == 409
    create(account, "/holidays", day="2027-01-15", name="Pongal", location_id=place)
    listed = account.call("GET", "/holidays", params={"year": 2027}).json()
    assert [(h["name"], h["location_name"]) for h in listed] == [
        ("Pongal", "Chennai"),
        ("Republic Day", None),
    ]
    assert account.call("GET", "/holidays", params={"year": 2026}).json() == []
    assert account.call("DELETE", f"/locations/{place}").status_code == 409
    assert account.call("DELETE", f"/holidays/{row['id']}").status_code == 204
    assert account.call("DELETE", f"/holidays/{uuid.uuid4()}").status_code == 404


def test_migration_upgrades_existing_organizations(
    make_account: MakeAccount, owner_engine: Engine
) -> None:
    from alembic import command
    from alembic.config import Config

    account = make_account()
    config = Config("alembic.ini")
    command.downgrade(config, "0001")
    try:
        with owner_engine.begin() as conn:
            # The state that release 0001 created.
            conn.execute(
                text(
                    "UPDATE roles SET permissions = '{members.read,organization.read}'"
                    " WHERE key IN ('team_manager', 'supervisor')"
                )
            )
    finally:
        command.upgrade(config, "head")
    roles = {r["key"]: r["permissions"] for r in account.call("GET", "/roles").json()}
    assert roles["supervisor"] == [
        "activity.read",
        "ai.use",
        "attendance.read",
        "devices.read",
        "employees.read",
        "organization.read",
        "reports.create",
    ]
    assert "employees.manage" in roles["hr_manager"]
    assert {"ai.manage", "categories.manage"} <= set(roles["admin"])
    assert "ai.manage" not in roles["hr_manager"]
    assert len(account.call("GET", "/categories").json()) == 7
    assert len(account.call("GET", "/schedules").json()[0]["days"]) == 5
    policy = account.call("GET", "/policies").json()[0]
    assert (policy["is_default"], policy["record_activity"]) == (True, False)
