import json
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import timedelta
from typing import Any

import pytest
from redis.asyncio import Redis
from redis.exceptions import ConnectionError as RedisConnectionError
from sqlalchemy import Engine, text
from starlette.websockets import WebSocketDisconnect

from app.core.config import get_settings
from app.live import router as live_router
from app.live import service as live_service
from app.portal import router as portal_router
from tests.conftest import Account, login
from tests.test_devices import Agent, event, last_seen, link
from tests.test_employees import MakeClient, Org, org  # noqa: F401
from tests.test_monitoring import (
    accept,
    ago,
    allow_everything,
    change,
    day,
    default_policy,
    send,
    span,
)
from tests.test_structure import create


def now(activity: str = "active", minutes: float = 5, **more: Any) -> dict[str, Any]:
    return {"activity": activity, "since": ago(minutes=minutes).isoformat(), **more}


def beat(agent: Agent, state: dict[str, Any] | None, **fields: Any) -> None:
    response = agent.beat(now=state, **fields)
    assert response.status_code == 200, response.text


def shown(account: Account, query: str = "") -> dict[str, Any]:
    response = account.call("GET", f"/live?{query}")
    assert response.status_code == 200, response.text
    return {person["employee_name"]: person for person in response.json()["items"]}


@pytest.fixture
def ravi(org: Org, new_client: MakeClient) -> Agent:  # noqa: F811
    allow_everything(org.owner)
    agent = link(new_client, org.owner, org.employee("Ravi Kumar"))
    accept(agent)
    return agent


def test_shows_what_happens_now(org: Org, ravi: Agent) -> None:  # noqa: F811
    org.employee("No Computer")
    beat(ravi, now(program="EXCEL.EXE", website="docs.example"))
    people = shown(org.owner)
    assert people["Ravi Kumar"]["state"] == "active"
    assert people["Ravi Kumar"]["program"] == "EXCEL.EXE"
    assert people["Ravi Kumar"]["website"] == "docs.example"
    assert (people["No Computer"]["state"], people["No Computer"]["since"]) == ("offline", None)

    # Programs belong to work only.
    beat(ravi, now("idle", program="EXCEL.EXE", website="docs.example"))
    person = shown(org.owner)["Ravi Kumar"]
    assert (person["state"], person["program"], person["website"]) == ("idle", None, None)
    beat(ravi, now("break"))
    assert shown(org.owner)["Ravi Kumar"]["state"] == "break"
    beat(ravi, None)
    assert shown(org.owner)["Ravi Kumar"]["state"] == "connected"

    body = org.owner.call("GET", "/live?state=offline&page_size=1").json()
    assert [p["employee_name"] for p in body["items"]] == ["No Computer"]
    assert (body["total"], body["counts"]["connected"], body["counts"]["offline"]) == (1, 1, 1)


def test_shows_the_attendance_of_the_running_day(org: Org, ravi: Agent) -> None:  # noqa: F811
    start = ago(minutes=30)
    assert send(ravi, [span("active", start, 20)]).status_code == 200
    beat(ravi, now())
    query = "search=ravi"
    person = shown(org.owner, query)["Ravi Kumar"]
    assert person["first_in"] is not None
    assert person["attendance_seconds"] == 20 * 60
    assert person["last_seen_at"] is not None
    assert shown(org.owner, "search=nobody") == {}
    assert shown(org.owner, f"employee_id={person['employee_id']}") != {}

    # The working day changes 4 hours before the shift, so it can be yesterday in UTC.
    days = org.owner.call(
        "GET", f"/attendance/{person['employee_id']}?first_day={day(-1)}&last_day={day(1)}"
    ).json()
    current = [entry for entry in days if entry["is_current"]]
    assert len(current) == 1
    assert current[0]["attendance_seconds"] == 20 * 60
    summary = org.owner.call("GET", f"/attendance/summary?day={current[0]['day']}").json()
    assert (summary["present"], summary["active_seconds"]) == (1, 20 * 60)


def test_goodbye_and_silence_mean_offline(
    org: Org,  # noqa: F811
    ravi: Agent,
    owner_engine: Engine,
) -> None:
    beat(ravi, now())
    ravi.send(event("agent_started", timedelta(minutes=-1)), event("computer_stopping"))
    assert shown(org.owner)["Ravi Kumar"]["state"] == "offline"
    assert org.owner.call("GET", f"/devices/{ravi.id}").json()["status"] == "offline"
    assert org.owner.call("GET", "/devices?status=online").json()["total"] == 0

    beat(ravi, now())
    assert shown(org.owner)["Ravi Kumar"]["state"] == "active"
    last_seen(owner_engine, ravi, timedelta(minutes=30))
    assert shown(org.owner)["Ravi Kumar"]["state"] == "offline"


def test_policy_limits_the_live_state(org: Org, ravi: Agent) -> None:  # noqa: F811
    everything = now(program="EXCEL.EXE", website="mail.bank.example")
    policy = default_policy(org.owner)
    policy = change(org.owner, policy, excluded_websites=["bank.example"])
    beat(ravi, everything)
    person = shown(org.owner)["Ravi Kumar"]
    assert (person["program"], person["website"]) == ("EXCEL.EXE", None)

    policy = change(org.owner, policy, record_applications=False)
    beat(ravi, everything)
    assert shown(org.owner)["Ravi Kumar"]["program"] is None

    change(org.owner, policy, record_activity=False, record_websites=False)
    beat(ravi, everything)
    assert shown(org.owner)["Ravi Kumar"]["state"] == "connected"


def test_nothing_live_before_the_notice_is_accepted(
    org: Org,  # noqa: F811
    new_client: MakeClient,
) -> None:
    agent = link(new_client, org.owner, org.employee("Ravi Kumar"))
    allow_everything(org.owner)
    beat(agent, now(program="EXCEL.EXE"))
    person = shown(org.owner)["Ravi Kumar"]
    assert (person["state"], person["program"]) == ("connected", None)


@pytest.mark.parametrize(
    "state",
    [
        now(website="https://docs.example/secret?token=1"),
        now(window_title="Salary letter"),
        now("sleeping"),
        {"activity": "active"},
    ],
)
def test_more_than_the_state_is_refused(ravi: Agent, state: dict[str, Any]) -> None:
    assert ravi.beat(now=state).status_code == 422


def test_the_most_active_computer_counts(
    org: Org,  # noqa: F811
    new_client: MakeClient,
) -> None:
    allow_everything(org.owner)
    person = org.employee("Ravi Kumar")
    first, second = link(new_client, org.owner, person), link(new_client, org.owner, person)
    for agent, state in ((first, now()), (second, now("idle"))):
        accept(agent)
        beat(agent, state)
    body = org.owner.call("GET", "/live").json()
    assert (body["total"], body["items"][0]["state"]) == (1, "active")


def test_who_may_look(org: Org, new_client: MakeClient, make_account: Any) -> None:  # noqa: F811
    lead_record = org.employee("Leela Nair")
    team = create(org.owner, "/teams", name="Tier 1", lead_ids=[lead_record["id"]])["id"]
    inside = org.employee("Ravi Kumar", team_id=team)
    org.employee("Outside Person")
    lead = org.join(lead_record, "team_manager")
    body = lead.call("GET", "/live").json()
    assert [p["employee_name"] for p in body["items"]] == ["Ravi Kumar"]
    assert sum(body["counts"].values()) == 1
    assert list(shown(org.owner, f"team_id={team}")) == ["Ravi Kumar"]
    assert org.join(inside).call("GET", "/live").status_code == 403

    other = make_account()
    assert shown(other) == {}
    headers = {"X-Organization-ID": org.owner.org_id}
    assert other.call("GET", "/live", headers=headers).status_code == 404


@contextmanager
def connected(account: Account, **changes: str) -> Iterator[Any]:
    hello = {"token": account.token, "organization_id": account.org_id, **changes}
    with account.client.websocket_connect("/api/v1/live/changes") as socket:
        socket.send_text(json.dumps(hello))
        yield socket


def refusal(account: Account, **changes: str) -> int:
    with connected(account, **changes) as socket, pytest.raises(WebSocketDisconnect) as closed:
        socket.receive_text()
    return closed.value.code


def test_changes_are_announced(
    org: Org,  # noqa: F811
    ravi: Agent,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    announced: list[Any] = []
    announce = live_service.announce

    async def counted(org_id: Any) -> None:
        announced.append(org_id)
        await announce(org_id)

    monkeypatch.setattr(live_service, "announce", counted)
    monkeypatch.setattr(live_router, "QUIET_SECONDS", 0.1)
    with connected(org.owner) as socket:
        assert socket.receive_text() == "ready"
        beat(ravi, now())
        assert socket.receive_text() == "changed"
        # Nothing new, no news.
        beat(ravi, now())
        assert len(announced) == 1
        ravi.send(event("agent_stopped"))
        assert socket.receive_text() == "changed"


def test_a_quiet_connection_says_that_it_is_there(
    org: Org,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(live_router, "HERE_SECONDS", 1)
    with connected(org.owner) as socket:
        assert [socket.receive_text() for _ in range(3)] == ["ready", "here", "here"]


def test_changes_need_access(
    org: Org,  # noqa: F811
    make_account: Callable[..., Account],
) -> None:
    other = make_account()
    assert refusal(other, organization_id=org.owner.org_id) == 4404
    assert refusal(org.owner, token="nonsense") == 4401
    assert refusal(org.owner, organization_id="nonsense") == 4400
    assert refusal(org.owner, extra="field") == 4400
    assert refusal(org.join(org.employee("Ravi Kumar"))) == 4403


def test_news_stays_in_its_organization(
    org: Org,  # noqa: F811
    ravi: Agent,
    make_account: Callable[..., Account],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(live_router, "QUIET_SECONDS", 0.1)
    # The other connection ends by itself, and must not have heard anything until then.
    monkeypatch.setattr(live_router, "CHECK_SECONDS", 1)
    other = make_account()
    with connected(other) as socket:
        assert socket.receive_text() == "ready"
        beat(ravi, now())
        assert other.call("POST", "/auth/logout").status_code == 204
        with pytest.raises(WebSocketDisconnect) as closed:
            socket.receive_text()
    assert closed.value.code == 4401


def test_lost_membership_ends_the_connection(
    org: Org,  # noqa: F811
    owner_engine: Engine,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(live_router, "CHECK_SECONDS", 0.2)
    with connected(org.owner) as socket:
        assert socket.receive_text() == "ready"
        with owner_engine.begin() as conn:
            conn.execute(
                text("DELETE FROM organization_memberships WHERE organization_id = :org"),
                {"org": org.owner.org_id},
            )
        with pytest.raises(WebSocketDisconnect) as closed:
            socket.receive_text()
    assert closed.value.code == 4404


def test_heartbeat_survives_lost_news(ravi: Agent, monkeypatch: pytest.MonkeyPatch) -> None:
    class Broken:
        async def publish(self, *_: Any) -> None:
            raise RedisConnectionError

    monkeypatch.setattr(live_service, "get_redis", Broken)
    beat(ravi, now())


def test_open_pages_cannot_use_up_the_connections(
    org: Org,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    url = get_settings().redis_url.get_secret_value()
    small = Redis.from_url(url, decode_responses=True, max_connections=1)
    monkeypatch.setattr(live_router, "get_listening_redis", lambda: small)
    with connected(org.owner) as socket:
        assert socket.receive_text() == "ready"
        # The page hears "try again later", and requests still work.
        assert refusal(org.owner) == 1013
        assert login(org.owner.client, org.owner.email).status_code == 200


def test_connections_are_limited(org: Org, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    monkeypatch.setattr(live_router, "CONNECTIONS", live_router.Limit("live-connections", 1, 60))
    with connected(org.owner) as socket:
        assert socket.receive_text() == "ready"
    assert refusal(org.owner) == 4429


def test_employees_see_and_export_their_own(
    org: Org,  # noqa: F811
    new_client: MakeClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allow_everything(org.owner)
    ravi_record, other_record = org.employee("Ravi Kumar"), org.employee("Other Person")
    for record, site in ((ravi_record, "own.example"), (other_record, "other.example")):
        agent = link(new_client, org.owner, record)
        accept(agent)
        beat(agent, now(website=site))
        start = ago(hours=30)
        sent = send(agent, [span("active", start, 5)], [span("website", start, 5, name=site)])
        assert sent.status_code == 200, sent.text
    own = org.join(ravi_record)
    live = own.call("GET", "/employee/live").json()
    assert (live["employee_name"], live["website"]) == ("Ravi Kumar", "own.example")

    query = f"first_day={day(-3)}&last_day={day(1)}"
    exported = own.call("GET", f"/employee/export?{query}")
    assert exported.status_code == 200, exported.text
    data = exported.json()
    assert data["full_name"] == "Ravi Kumar"
    assert [entry["name"] for entry in data["usage"]] == ["own.example"]
    assert [entry["kind"] for entry in data["activity"]] == ["active"]
    assert len(data["attendance"]) == 5
    assert "other" not in exported.text.lower()

    long = f"first_day={day(-40)}&last_day={day()}"
    assert own.call("GET", f"/employee/export?{long}").status_code == 422
    # The owner has no employee record.
    assert org.owner.call("GET", f"/employee/export?{query}").status_code == 404
    monkeypatch.setattr(portal_router, "EXPORTS", portal_router.Limit("own-export", 1, 60))
    assert own.call("GET", f"/employee/export?{query}").status_code == 429
