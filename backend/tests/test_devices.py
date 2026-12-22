import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import Engine, text
from sqlalchemy.exc import DBAPIError

from tests.conftest import Account
from tests.test_employees import MakeAccount, MakeClient, Org, org  # noqa: F401
from tests.test_structure import create

INFO = {"os_version": "Windows 11 24H2", "agent_version": "0.4.0"}


def stamp(offset: timedelta = timedelta()) -> str:
    return (datetime.now(UTC) + offset).isoformat()


def token_for(account: Account, employee: Any) -> str:
    response = account.call("POST", "/devices/enrollments", json={"employee_id": employee["id"]})
    assert response.status_code == 201, response.text
    return str(response.json()["link"].split("#token=")[1])


class Agent:
    """Speaks to the API as the desktop agent does."""

    def __init__(self, new_client: MakeClient, device_id: str, credential: str) -> None:
        self.client = new_client()
        self.id = device_id
        self.credential = credential

    def call(self, action: str, body: Any = None, method: str = "POST") -> Any:
        return self.client.request(
            method,
            f"/api/v1/devices/{self.id}/{action}",
            json=body,
            headers={"Authorization": f"Bearer {self.credential}"},
        )

    def beat(self, **fields: Any) -> Any:
        return self.call("heartbeat", {"sent_at": stamp(), **INFO, **fields})

    def send(self, *events: dict[str, Any], sent_at: str | None = None) -> Any:
        return self.call("events", {"sent_at": sent_at or stamp(), "events": list(events)})


def event(kind: str = "agent_started", offset: timedelta = timedelta()) -> dict[str, Any]:
    return {"id": str(uuid.uuid4()), "kind": kind, "occurred_at": stamp(offset)}


def enroll(new_client: MakeClient, token: str, notice: str | None = None) -> Any:
    if notice is None:
        preview = new_client().post("/api/v1/devices/enroll/preview", json={"token": token})
        notice = preview.json().get("notice_version", "none")
    body = {"token": token, "accepted_notice_version": notice, "name": "DESK-7", **INFO}
    return new_client().post("/api/v1/devices/enroll", json=body)


def link(new_client: MakeClient, account: Account, employee: Any) -> Agent:
    response = enroll(new_client, token_for(account, employee))
    assert response.status_code == 201, response.text
    body = response.json()
    return Agent(new_client, body["device_id"], body["credential"])


def last_seen(engine: Engine, agent: Agent, ago: timedelta) -> None:
    with engine.begin() as conn:
        values = {"at": datetime.now(UTC) - ago, "id": agent.id}
        conn.execute(text("UPDATE devices SET last_seen_at = :at WHERE id = :id"), values)
        conn.execute(
            text("UPDATE device_status_history SET at = :at WHERE device_id = :id"), values
        )


def test_link_and_report(org: Org, new_client: MakeClient) -> None:  # noqa: F811
    person = org.employee("Ravi Kumar")
    token = token_for(org.owner, person)
    preview = new_client().post("/api/v1/devices/enroll/preview", json={"token": token})
    assert preview.json()["employee_name"] == "Ravi Kumar"
    assert preview.json()["data_collected"]

    # Nobody can accept a notice that was not shown, and the link survives the attempt.
    assert enroll(new_client, token, notice="unseen").json()["error"]["code"] == "notice_changed"
    body = enroll(new_client, token).json()
    agent = Agent(new_client, body["device_id"], body["credential"])
    assert agent.beat().json()["rotate_credential"] is False
    assert agent.send(event()).json() == {"stored": 1, "duplicates": 0}

    listed = org.owner.call("GET", "/devices").json()["items"][0]
    assert (listed["name"], listed["status"], listed["issues"]) == ("DESK-7", "online", [])
    detail = org.owner.call("GET", f"/devices/{agent.id}").json()
    assert [e["kind"] for e in detail["events"]] == ["agent_started"]
    assert [c["status"] for c in detail["status_changes"]] == ["online"]


def test_enrollment_link_works_once(
    org: Org,  # noqa: F811
    new_client: MakeClient,
    owner_engine: Engine,
) -> None:
    person = org.employee("Ravi Kumar")
    token = token_for(org.owner, person)
    with ThreadPoolExecutor(6) as pool:
        codes = sorted(
            r.status_code for r in pool.map(lambda _: enroll(new_client, token), "x" * 6)
        )
    assert codes == [201, 400, 400, 400, 400, 400]

    replaced = token_for(org.owner, person)
    expired = token_for(org.owner, person)
    assert enroll(new_client, replaced).status_code == 400
    with owner_engine.begin() as conn:
        conn.execute(text("UPDATE device_enrollments SET expires_at = now()"))
    assert enroll(new_client, expired).status_code == 400


def test_token_is_bound_to_its_organization(
    org: Org,  # noqa: F811
    new_client: MakeClient,
    make_account: MakeAccount,
) -> None:
    token = token_for(org.owner, org.employee("Ravi Kumar"))
    forged = f"{make_account().org_id}.{token.partition('.')[2]}"
    assert enroll(new_client, forged).status_code == 400
    assert enroll(new_client, "x" * 50).status_code == 400


def test_credentials_are_checked(
    org: Org,  # noqa: F811
    new_client: MakeClient,
    make_account: MakeAccount,
) -> None:
    first = link(new_client, org.owner, org.employee("Ravi Kumar"))
    second = link(new_client, org.owner, org.employee("Leela Nair"))

    borrowed = Agent(new_client, second.id, first.credential)
    assert borrowed.beat().status_code == 403
    other_org = f"{make_account().org_id}.{first.credential.partition('.')[2]}"
    for credential in ("", "nonsense", other_org, org.owner.token, first.credential + "x"):
        response = Agent(new_client, first.id, credential).beat()
        assert response.status_code == 401, credential
    # A device credential is not a sign-in.
    headers = {"Authorization": f"Bearer {first.credential}", "X-Organization-ID": org.owner.org_id}
    assert first.client.get("/api/v1/employees", headers=headers).status_code == 401


def test_events_are_stored_once_and_cannot_be_rewritten(
    org: Org,  # noqa: F811
    new_client: MakeClient,
    owner_engine: Engine,
    app_engine: Engine,
) -> None:
    agent = link(new_client, org.owner, org.employee("Ravi Kumar"))
    events = [event("computer_started", timedelta(hours=-1)), event()]
    assert agent.send(*events).json() == {"stored": 2, "duplicates": 0}
    assert agent.send(*events, event("agent_stopped")).json() == {"stored": 1, "duplicates": 2}
    assert agent.send(events[0], events[0]).json() == {"stored": 0, "duplicates": 2}

    # Another device may use the same ID by chance or on purpose, without any effect here.
    other = link(new_client, org.owner, org.employee("Leela Nair"))
    assert other.send(events[0]).json()["stored"] == 1

    with app_engine.connect() as conn, pytest.raises(DBAPIError, match="permission denied"):
        conn.execute(text("UPDATE device_events SET occurred_at = now()"))


@pytest.mark.parametrize(
    "bad",
    [
        {"kind": "keystrokes"},
        {"occurred_at": "2026-01-01T10:00:00"},
        {"window_title": "Bank"},
    ],
)
def test_unknown_event_data_is_refused(
    org: Org,  # noqa: F811
    new_client: MakeClient,
    bad: dict[str, Any],
) -> None:
    agent = link(new_client, org.owner, org.employee("Ravi Kumar"))
    assert agent.send({**event(), **bad}).status_code == 422
    assert agent.beat(last_error="C:\\Users\\ravi\\secret.docx").status_code == 422


def test_wrong_clock_is_corrected_and_shown(
    org: Org,  # noqa: F811
    new_client: MakeClient,
) -> None:
    agent = link(new_client, org.owner, org.employee("Ravi Kumar"))
    ahead = timedelta(hours=5)
    agent.send(event(offset=ahead - timedelta(minutes=30)), sent_at=stamp(ahead))
    agent.beat(sent_at=stamp(ahead))
    detail = org.owner.call("GET", f"/devices/{agent.id}").json()
    assert detail["issues"] == ["clock_wrong"]
    happened = datetime.fromisoformat(detail["events"][0]["occurred_at"])
    assert abs(datetime.now(UTC) - timedelta(minutes=30) - happened) < timedelta(seconds=20)
    # No clock, however wrong, breaks the heartbeat or puts an event in the future.
    assert agent.beat(sent_at="0001-01-02T00:00:00Z").status_code == 200
    assert agent.send(event(offset=timedelta(minutes=4))).status_code == 200
    events = org.owner.call("GET", f"/devices/{agent.id}").json()["events"]
    assert all(datetime.fromisoformat(e["occurred_at"]) <= datetime.now(UTC) for e in events)


def test_offline_and_back(
    org: Org,  # noqa: F811
    new_client: MakeClient,
    owner_engine: Engine,
) -> None:
    agent = link(new_client, org.owner, org.employee("Ravi Kumar"))

    def listed(status: str) -> int:
        return int(org.owner.call("GET", f"/devices?status={status}").json()["total"])

    assert (listed("online"), listed("offline")) == (1, 0)
    last_seen(owner_engine, agent, timedelta(hours=2))
    assert (listed("online"), listed("offline")) == (0, 1)
    agent.beat(pending_events=900, lost_events=3, last_error="storage_failed")
    detail = org.owner.call("GET", f"/devices/{agent.id}").json()
    assert detail["status"] == "online"
    assert detail["issues"] == ["events_waiting", "events_lost", "agent_error"]
    assert org.owner.call("GET", "/devices?status=problems").json()["total"] == 1
    agent.beat()
    assert org.owner.call("GET", "/devices?status=problems").json()["total"] == 0
    changes = detail["status_changes"]
    assert [c["status"] for c in changes] == ["online", "offline", "online"]
    gap = datetime.fromisoformat(changes[0]["at"]) - datetime.fromisoformat(changes[1]["at"])
    assert timedelta(minutes=119) < gap < timedelta(minutes=121)


def test_rotation_survives_a_lost_response(
    org: Org,  # noqa: F811
    new_client: MakeClient,
    owner_engine: Engine,
) -> None:
    agent = link(new_client, org.owner, org.employee("Ravi Kumar"))
    agent.beat()
    with owner_engine.begin() as conn:
        conn.execute(text("UPDATE device_credentials SET created_at = now() - interval '31 days'"))
    assert agent.beat().json()["rotate_credential"] is True

    lost = agent.call("credentials").json()["credential"]
    received = agent.call("credentials").json()["credential"]
    assert agent.beat().status_code == 200  # the old one works until the new one is used
    assert Agent(new_client, agent.id, lost).beat().status_code == 401
    renewed = Agent(new_client, agent.id, received)
    assert renewed.beat().json()["rotate_credential"] is False
    assert agent.beat().status_code == 401


def test_revoked_device_is_refused_at_once(
    org: Org,  # noqa: F811
    new_client: MakeClient,
) -> None:
    agent = link(new_client, org.owner, org.employee("Ravi Kumar"))
    revoked = org.owner.call("POST", f"/devices/{agent.id}/revoke")
    assert revoked.json()["status"] == "revoked"
    assert org.owner.call("POST", f"/devices/{agent.id}/revoke").status_code == 200
    for response in (agent.beat(), agent.send(event()), agent.call("credentials")):
        assert (response.status_code, response.json()["error"]["code"]) == (401, "device_revoked")
    assert org.owner.call("GET", "/devices").json()["total"] == 0
    assert org.owner.call("GET", "/devices?status=revoked").json()["total"] == 1


def test_deactivated_employee_loses_devices_and_open_links(
    org: Org,  # noqa: F811
    new_client: MakeClient,
) -> None:
    person = org.employee("Ravi Kumar")
    agent = link(new_client, org.owner, person)
    open_link = token_for(org.owner, person)
    assert org.owner.call("DELETE", f"/employees/{person['id']}").status_code == 204
    assert agent.beat().json()["error"]["code"] == "device_revoked"
    # Restoring the employee does not bring the computer or the link back.
    org.owner.call("PATCH", f"/employees/{person['id']}", json={"status": "active"})
    assert agent.beat().status_code == 401
    assert enroll(new_client, open_link).status_code == 400


def test_suspended_organization_stops_devices(
    org: Org,  # noqa: F811
    new_client: MakeClient,
    owner_engine: Engine,
) -> None:
    agent = link(new_client, org.owner, org.employee("Ravi Kumar"))
    with owner_engine.begin() as conn:
        conn.execute(text("UPDATE organizations SET status = 'suspended'"))
    assert agent.beat().json()["error"]["code"] == "organization_suspended"


def test_team_scope_and_portal(org: Org, new_client: MakeClient) -> None:  # noqa: F811
    lead_record = org.employee("Leela Nair")
    team = create(org.owner, "/teams", name="Tier 1", lead_ids=[lead_record["id"]])["id"]
    member = org.employee("Ravi Kumar", team_id=team)
    outsider = org.employee("Outside Person")
    inside, outside = (link(new_client, org.owner, p) for p in (member, outsider))

    lead = org.join(lead_record, "team_manager")
    assert [d["id"] for d in lead.call("GET", "/devices").json()["items"]] == [inside.id]
    assert lead.call("GET", f"/devices/{outside.id}").status_code == 404
    assert lead.call("POST", f"/devices/{inside.id}/revoke").status_code == 403

    own = org.join(member)
    assert own.call("GET", "/devices").status_code == 403
    assert [d["name"] for d in own.call("GET", "/employee/devices").json()] == ["DESK-7"]
    status = own.call("GET", "/employee/monitoring-status").json()
    assert status["monitoring_active"] is True
    assert status["data_collected"]
    org.owner.call("POST", f"/devices/{inside.id}/revoke")
    status = own.call("GET", "/employee/monitoring-status").json()
    assert (status["monitoring_active"], status["data_collected"]) == (False, [])


def test_device_calls_are_limited(org: Org, new_client: MakeClient) -> None:  # noqa: F811
    agent = link(new_client, org.owner, org.employee("Ravi Kumar"))
    codes = {agent.beat().status_code for _ in range(125)}
    assert codes == {200, 429}


@pytest.mark.parametrize("moment", ["0001-01-01T00:00:00Z", "9999-12-31T23:59:59Z"])
def test_an_impossible_time_is_a_wrong_request_and_no_fault(
    org: Org,  # noqa: F811
    new_client: MakeClient,
    moment: str,
) -> None:
    agent = link(new_client, org.owner, org.employee("Ravi Kumar"))
    now = datetime.now(UTC).isoformat()
    for sent, occurred in ((now, moment), (moment, now), (moment, moment)):
        event = {"id": str(uuid.uuid4()), "kind": "agent_started", "occurred_at": occurred}
        assert agent.call("events", {"sent_at": sent, "events": [event]}).status_code == 422
