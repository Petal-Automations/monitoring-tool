import uuid
from datetime import timedelta
from io import BytesIO
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import Engine, text
from sqlalchemy.exc import DBAPIError

from app.core.file_backup import export, restore
from app.core.storage import get_storage
from app.worker.erasure import erase, purge_recorded_data
from tests.conftest import PASSWORD, Account, Mailbox, login
from tests.test_devices import Agent
from tests.test_employees import MakeAccount, MakeClient, Org, org  # noqa: F401
from tests.test_monitoring import allow_everything, send, span, yesterday
from tests.test_screenshots import objects, picture, ready, upload


def run(engine: Engine, statement: str, **values: Any) -> Any:
    with engine.begin() as conn:
        result = conn.execute(text(statement), values)
        return result.scalar() if result.returns_rows else result.rowcount


def settings(account: Account, **fields: Any) -> Any:
    return account.call("PATCH", f"/organizations/{account.org_id}/settings", json=fields)


def error(answer: Any) -> tuple[int, str]:
    return answer.status_code, answer.json()["error"]["code"]


def recorded(engine: Engine, org_id: str) -> dict[str, int]:
    tables = ("activity_spans", "usage_spans", "daily_usage", "attendance_records", "device_events")
    return {
        table: run(engine, f"SELECT count(*) FROM {table} WHERE organization_id = :o", o=org_id)
        for table in tables
    }


def work_on(agent: Agent, days_ago: int) -> dict[str, int]:
    start = yesterday("10:00") - timedelta(days=days_ago - 1)
    answer = send(
        agent, [span("active", start, 30)], [span("application", start, 30, name="Excel")]
    )
    return dict(answer.json())


def test_old_activity_is_deleted_and_new_kept(
    org: Org,  # noqa: F811
    new_client: MakeClient,
    owner_engine: Engine,
) -> None:
    allow_everything(org.owner)
    agent = ready(org, new_client)
    for days_ago in (1, 20, 50):
        assert work_on(agent, days_ago) == {"stored": 2, "ignored": 0}
    new = org.owner.call("GET", f"/organizations/{org.owner.org_id}/settings").json()
    assert (new["activity_keep_days"], new["attendance_keep_days"]) == (365, None)

    assert settings(org.owner, activity_keep_days=30).json()["delete_from"] is not None
    # A wrong number can be corrected for a day.
    assert purge_recorded_data() == {"deleted": 0}
    run(owner_engine, "UPDATE organization_settings SET delete_from = now()")
    assert purge_recorded_data() == {"deleted": 2}
    left = recorded(owner_engine, org.owner.org_id)
    assert (left["activity_spans"], left["usage_spans"], left["daily_usage"]) == (2, 2, 2)
    # Without a time of its own, attendance stays.
    assert left["attendance_records"] == 3
    # A computer that was away for long cannot bring a deleted day back or replace its attendance.
    assert work_on(agent, 50) == {"stored": 0, "ignored": 2}
    assert work_on(agent, 25) == {"stored": 2, "ignored": 0}

    assert settings(org.owner, attendance_keep_days=40).status_code == 200
    run(owner_engine, "UPDATE organization_settings SET delete_from = now()")
    purge_recorded_data()
    assert recorded(owner_engine, org.owner.org_id)["attendance_records"] == 3


def test_retention_only_concerns_the_own_organization(
    org: Org,  # noqa: F811
    make_account: MakeAccount,
    new_client: MakeClient,
    owner_engine: Engine,
) -> None:
    allow_everything(org.owner)
    work_on(ready(org, new_client), 50)
    settings(make_account(), activity_keep_days=30)
    run(owner_engine, "UPDATE organization_settings SET delete_from = now()")
    assert purge_recorded_data() == {"deleted": 0}


def test_retention_rules(org: Org) -> None:  # noqa: F811
    assert settings(org.owner, activity_keep_days=29).status_code == 422
    assert error(settings(org.owner, attendance_keep_days=364)) == (422, "invalid_retention")
    assert settings(org.owner, attendance_keep_days=400).status_code == 200
    assert error(settings(org.owner, activity_keep_days=None)) == (422, "invalid_retention")
    both = settings(org.owner, activity_keep_days=None, attendance_keep_days=None)
    assert both.status_code == 200


def test_a_former_employee_is_erased_after_a_week(
    org: Org,  # noqa: F811
    new_client: MakeClient,
    owner_engine: Engine,
    app_engine: Engine,
) -> None:
    allow_everything(org.owner)
    agent, other = ready(org, new_client), ready(org, new_client, "Meena Das")
    for computer in (agent, other):
        work_on(computer, 1)
        upload(computer, picture())
    people = org.owner.call("GET", "/employees").json()["items"]
    ravi = next(p for p in people if p["full_name"] == "Ravi Kumar")
    url = f"/employees/{ravi['id']}"
    name = {"full_name": "Ravi Kumar"}
    assert error(org.owner.call("POST", f"{url}/erasure", json=name)) == (409, "still_active")
    assert org.owner.call("DELETE", url).status_code == 204
    wrong = org.owner.call("POST", f"{url}/erasure", json={"full_name": "Ravi"})
    assert error(wrong) == (400, "wrong_name")
    assert org.owner.call("POST", f"{url}/erasure", json=name).json()["erase_at"] is not None

    # It can be stopped, and whoever returns is not erased.
    assert org.owner.call("DELETE", f"{url}/erasure").json()["erase_at"] is None
    org.owner.call("POST", f"{url}/erasure", json=name)
    back = org.owner.call("PATCH", url, json={"status": "active"}).json()
    assert back["erase_at"] is None
    org.owner.call("DELETE", url)
    org.owner.call("POST", f"{url}/erasure", json=name)

    assert erase() == {"employees": 0, "organizations": 0}
    # Not even the application itself can do it earlier.
    with app_engine.connect() as conn, pytest.raises(DBAPIError, match="has not come"):
        conn.execute(text(f"SELECT erase_employee('{org.owner.org_id}', '{ravi['id']}')"))
    folder = f"{org.owner.org_id}/screenshots/"
    assert len(objects(folder)) == 2
    run(owner_engine, "UPDATE employees SET erase_at = now() WHERE erase_at IS NOT NULL")
    assert erase()["employees"] == 1

    assert org.owner.call("GET", url).status_code == 404
    left = recorded(owner_engine, org.owner.org_id)
    assert (left["activity_spans"], left["usage_spans"], left["attendance_records"]) == (1, 1, 1)
    assert len(objects(folder)) == 1
    log = org.owner.call("GET", "/audit-logs?page_size=100").json()["items"]
    assert {"employee.erasure_scheduled", "employee.erased"} <= {entry["action"] for entry in log}
    assert "Ravi" not in str(log)


def test_an_organization_is_deleted_after_two_weeks(
    org: Org,  # noqa: F811
    make_account: MakeAccount,
    new_client: MakeClient,
    owner_engine: Engine,
    app_engine: Engine,
    mailbox: Mailbox,
) -> None:
    allow_everything(org.owner)
    agent = ready(org, new_client)
    work_on(agent, 1)
    upload(agent, picture())
    admin = org.join(org.employee("Asha Rao"), "admin")
    bystander = make_account()
    org_id = org.owner.org_id
    url = f"/organizations/{org_id}/deletion"
    body = {"name": "Acme Works", "password": PASSWORD}
    assert error(admin.call("POST", url, json=body)) == (403, "forbidden")
    assert error(org.owner.call("POST", url, json={**body, "name": "Acme"})) == (400, "wrong_name")
    assert error(org.owner.call("POST", url, json={**body, "password": "x"})) == (
        400,
        "invalid_password",
    )
    assert org.owner.call("POST", url, json=body).json()["delete_at"] is not None
    subject = "One of your organizations will be deleted"
    assert [to for to, about, _ in mailbox.messages if about == subject] == [org.owner.email]
    assert org.owner.call("DELETE", url).json()["delete_at"] is None
    org.owner.call("POST", url, json=body)

    assert erase() == {"employees": 0, "organizations": 0}
    with app_engine.connect() as conn, pytest.raises(DBAPIError, match="has not come"):
        conn.execute(text(f"SELECT delete_organization('{org_id}', 10)"))
    assert org.owner.call("GET", "/employees").status_code == 200

    run(owner_engine, "UPDATE organizations SET delete_at = now() WHERE id = :o", o=org_id)
    erase()
    assert org.owner.call("GET", "/employees").status_code == 404
    assert objects(f"{org_id}/") == []
    with owner_engine.connect() as conn:
        tables = conn.scalars(
            text(
                "SELECT table_name FROM information_schema.columns "
                "WHERE column_name = 'organization_id' AND table_schema = 'public'"
            )
        ).all()
        assert len(tables) > 30
        for table in tables:
            query = text(f"SELECT count(*) FROM {table} WHERE organization_id = :o")
            assert conn.scalar(query, {"o": org_id}) == 0, table
        assert "organization_deleted" in conn.scalars(text("SELECT action FROM admin_actions"))
    # The accounts of the people stay, and so does everyone else.
    assert org.owner.call("GET", "/auth/me").json()["memberships"] == []
    assert bystander.call("GET", "/employees").status_code == 200


def test_an_organization_with_a_running_subscription_is_kept(
    org: Org,  # noqa: F811
    owner_engine: Engine,
) -> None:
    run(
        owner_engine,
        "UPDATE subscriptions SET status = 'active', external_id = 'sub_1', cancel_at_end = false",
    )
    url = f"/organizations/{org.owner.org_id}/deletion"
    body = {"name": "Acme Works", "password": PASSWORD}
    assert error(org.owner.call("POST", url, json=body)) == (409, "subscription_running")
    # Also when someone subscribed after the decision.
    run(owner_engine, "UPDATE organizations SET delete_at = now()")
    erase()
    assert org.owner.call("GET", "/employees").status_code == 200
    run(owner_engine, "UPDATE subscriptions SET cancel_at_end = true")
    erase()
    assert org.owner.call("GET", "/employees").status_code == 404


def test_a_person_deletes_their_account(
    org: Org,  # noqa: F811
    owner_engine: Engine,
) -> None:
    person = org.employee("Ravi Kumar")
    ravi = org.join(person)
    path = "/auth/delete-account"
    assert error(ravi.call("POST", path, json={"password": "x"})) == (400, "invalid_password")
    assert error(org.owner.call("POST", path, json={"password": PASSWORD})) == (409, "last_owner")
    assert ravi.call("POST", path, json={"password": PASSWORD}).status_code == 204
    assert ravi.call("GET", "/auth/me").status_code == 401
    assert login(ravi.client, ravi.email).status_code == 401
    assert run(owner_engine, "SELECT count(*) FROM users WHERE email = :e", e=ravi.email) == 0
    # The record of the organization stays, without an account.
    kept = org.owner.call("GET", f"/employees/{person['id']}").json()
    assert (kept["full_name"], kept["access"]) == ("Ravi Kumar", "none")


def test_a_second_owner_can_leave(org: Org) -> None:  # noqa: F811
    other = org.join(org.employee("Meena Das"), "owner")
    path, body = "/auth/delete-account", {"password": PASSWORD}
    assert org.owner.call("POST", path, json=body).status_code == 204
    assert error(other.call("POST", path, json=body)) == (409, "last_owner")


def test_the_application_cannot_delete_recorded_data(app_engine: Engine) -> None:
    for table in ("usage_spans", "activity_spans", "device_events", "audit_logs", "organizations"):
        with app_engine.connect() as conn, pytest.raises(DBAPIError, match="permission denied"):
            conn.execute(text(f"DELETE FROM {table}"))


def test_files_survive_a_backup(tmp_path: Path) -> None:
    storage, key = get_storage(), f"{uuid.uuid4()}/picture"
    storage.put(key, BytesIO(b"content"), content_type="image/jpeg")
    archive = tmp_path / "files.tar"
    with archive.open("wb") as target:
        assert export(target) == len(objects(""))
    storage.delete([key])
    with archive.open("rb") as source:
        restore(source)
    restored = next(file for file in storage.every_file() if file.key == key)
    assert (restored.body.read(), restored.content_type) == (b"content", "image/jpeg")
