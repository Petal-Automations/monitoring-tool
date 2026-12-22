import smtplib
from datetime import UTC, date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from kombu.exceptions import OperationalError
from sqlalchemy import Engine, text

from app.core.storage import get_storage
from app.notifications import checks, email
from app.notifications.checks import attendance_summaries, check
from app.notifications.outbox import MAX_ATTEMPTS, send_waiting
from app.reports.schedules import days_before, next_run, run_schedules
from app.worker.celery_app import celery_app
from app.worker.maintenance import purge_notifications
from tests.conftest import PASSWORD, Account, Mailbox
from tests.test_ai import Stand, become, say, stand, turn_on  # noqa: F401
from tests.test_billing import Shop, buy, now_has, pass_time, shop  # noqa: F401
from tests.test_devices import last_seen, link
from tests.test_employees import MakeAccount, MakeClient, Org, org  # noqa: F401
from tests.test_monitoring import allow_everything, day
from tests.test_platform import ask as ask_support
from tests.test_platform import given, staff  # noqa: F401
from tests.test_structure import create
from tests.test_tenancy import AddMember


@pytest.fixture(autouse=True, scope="module")
def _bucket() -> None:
    get_storage().create_bucket()


def told(account: Account, kind: str | None = None) -> list[dict[str, Any]]:
    response = account.call("GET", "/notifications")
    assert response.status_code == 200, response.text
    return [n for n in response.json()["items"] if kind in (None, n["kind"])]


def choose(account: Account, kind: str, *, in_app: bool, by_email: bool) -> Any:
    body = {"kind": kind, "in_app": in_app, "email": by_email}
    return account.call("PATCH", "/notifications/settings", json=body)


def join(org: Org, add_member: AddMember, make_account: MakeAccount, role: str) -> Account:  # noqa: F811
    account = make_account(org="Elsewhere")
    add_member(org.owner.org_id, account.email, role)
    return Account(account.client, account.email, account.token, org.owner.org_id)


def later(engine: Engine) -> None:
    """Let the pause after a failed email pass."""
    with engine.begin() as conn:
        conn.execute(text("UPDATE notifications SET send_after = now() WHERE email = 'waiting'"))


# Who hears about what


def test_a_new_computer_is_told_to_those_who_manage_computers(
    org: Org,  # noqa: F811
    new_client: MakeClient,
    add_member: AddMember,
    make_account: MakeAccount,
) -> None:
    hr = join(org, add_member, make_account, "hr_manager")
    supervisor = join(org, add_member, make_account, "supervisor")
    stranger = make_account(org="Other")
    link(new_client, org.owner, org.employee("Ravi Kumar"))
    for account in (org.owner, hr):
        found = told(account)
        assert [n["title"] for n in found] == ["New computer of Ravi Kumar"]
        assert "DESK-7" in found[0]["text"]
    assert told(supervisor) == told(stranger) == []


def test_people_without_the_whole_view_hear_only_about_their_teams(
    org: Org,  # noqa: F811
    new_client: MakeClient,
    owner_engine: Engine,
    add_member: AddMember,
    make_account: MakeAccount,
) -> None:
    lead = join(org, add_member, make_account, "supervisor")
    with owner_engine.begin() as conn:
        conn.execute(
            text(
                "UPDATE roles SET permissions = permissions || ARRAY['devices.manage']::varchar[]"
                " WHERE key = 'supervisor' AND organization_id = :org"
            ),
            {"org": org.owner.org_id},
        )
    leela = org.employee("Leela Nair")
    become(owner_engine, lead, "Leela Nair")
    team = create(org.owner, "/teams", name="Tier 1", lead_ids=[leela["id"]])["id"]
    link(new_client, org.owner, org.employee("Outside Person"))
    link(new_client, org.owner, org.employee("Ravi Kumar", team_id=team))
    assert [n["title"] for n in told(lead)] == ["New computer of Ravi Kumar"]
    assert len(told(org.owner)) == 2

    # A role that no longer covers it hides what was told before.
    with owner_engine.begin() as conn:
        conn.execute(
            text("UPDATE roles SET permissions = ARRAY['organization.read'] WHERE key = :key"),
            {"key": "supervisor"},
        )
    assert lead.call("GET", "/notifications").json() == {"unread": 0, "items": []}


def test_reading_and_choosing(org: Org, new_client: MakeClient) -> None:  # noqa: F811
    owner = org.owner
    for name in ("One", "Two"):
        link(new_client, owner, org.employee(name))
    first, second = told(owner)
    assert owner.call("GET", "/notifications").json()["unread"] == 2
    read = owner.call("POST", "/notifications/read", json={"ids": [first["id"]]})
    assert read.status_code == 204
    assert owner.call("GET", "/notifications").json()["unread"] == 1
    older = owner.call("GET", "/notifications", params={"before": first["created_at"]}).json()
    assert [n["id"] for n in older["items"]] == [second["id"]]
    owner.call("POST", "/notifications/read", json={})
    assert owner.call("GET", "/notifications").json()["unread"] == 0

    changed = choose(owner, "device_linked", in_app=False, by_email=False).json()
    assert {"kind": "device_linked", "in_app": False, "email": False} in changed
    link(new_client, owner, org.employee("Three"))
    assert len(told(owner)) == 2


def test_someone_elses_messages_stay_unread(
    org: Org,  # noqa: F811
    new_client: MakeClient,
    add_member: AddMember,
    make_account: MakeAccount,
) -> None:
    hr = join(org, add_member, make_account, "hr_manager")
    link(new_client, org.owner, org.employee("Ravi Kumar"))
    mine = told(org.owner)[0]["id"]
    assert hr.call("POST", "/notifications/read", json={"ids": [mine]}).status_code == 204
    assert org.owner.call("GET", "/notifications").json()["unread"] == 1
    # Billing is not for this role, so there is nothing to choose either.
    kinds = {s["kind"] for s in hr.call("GET", "/notifications/settings").json()}
    assert "subscription" not in kinds
    assert choose(hr, "subscription", in_app=True, by_email=True).status_code == 403


# Email


def test_an_email_is_tried_again_and_then_given_up(
    org: Org,  # noqa: F811
    new_client: MakeClient,
    mailbox: Mailbox,
    owner_engine: Engine,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    choose(org.owner, "device_linked", in_app=True, by_email=True)
    ravi = org.employee("Ravi Kumar")
    name = {"full_name": "Ravi\u2028Kumar"}
    assert org.owner.call("PATCH", f"/employees/{ravi['id']}", json=name).status_code == 200
    link(new_client, org.owner, ravi)
    before = len(mailbox.messages)

    def refuse(*_: Any) -> None:
        raise ConnectionRefusedError("no server")

    with monkeypatch.context() as patch:
        patch.setattr(email, "deliver", refuse)
        assert send_waiting() == {"sent": 0, "failed": 1}
    assert send_waiting() == {"sent": 0, "failed": 0}, "it waits before it tries again"
    later(owner_engine)
    assert send_waiting() == {"sent": 1, "failed": 0}
    assert send_waiting() == {"sent": 0, "failed": 0}
    address, subject, body = mailbox.messages[before]
    assert address == org.owner.email
    assert len(subject.splitlines()) == 1
    assert "/app/devices" in body
    assert "/app/notifications" in body

    link(new_client, org.owner, org.employee("Second"))
    monkeypatch.setattr(email, "deliver", refuse)
    for _ in range(MAX_ATTEMPTS + 1):
        later(owner_engine)
        send_waiting()
    with owner_engine.connect() as conn:
        row = conn.execute(
            text("SELECT email, attempts, error FROM notifications ORDER BY created_at DESC")
        ).first()
    assert row is not None
    assert tuple(row) == ("failed", MAX_ATTEMPTS, "ConnectionRefusedError")


def test_one_refused_address_does_not_stop_the_others(
    org: Org,  # noqa: F811
    new_client: MakeClient,
    add_member: AddMember,
    make_account: MakeAccount,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    hr = join(org, add_member, make_account, "hr_manager")
    for account in (org.owner, hr):
        choose(account, "device_linked", in_app=False, by_email=True)
    link(new_client, org.owner, org.employee("Ravi Kumar"))
    reached = []

    def deliver(to: str, *_: str) -> None:
        if to == hr.email:
            raise smtplib.SMTPRecipientsRefused({to: (550, b"unknown")})
        reached.append(to)

    monkeypatch.setattr(email, "deliver", deliver)
    assert send_waiting() == {"sent": 1, "failed": 1}
    assert reached == [org.owner.email]


def test_no_email_to_someone_who_left(
    org: Org,  # noqa: F811
    new_client: MakeClient,
    mailbox: Mailbox,
    owner_engine: Engine,
    add_member: AddMember,
    make_account: MakeAccount,
) -> None:
    hr = join(org, add_member, make_account, "hr_manager")
    choose(hr, "device_linked", in_app=True, by_email=True)
    link(new_client, org.owner, org.employee("Ravi Kumar"))
    with owner_engine.begin() as conn:
        conn.execute(
            text(
                "DELETE FROM organization_memberships WHERE organization_id = :org AND user_id ="
                " (SELECT id FROM users WHERE email = :email)"
            ),
            {"org": org.owner.org_id, "email": hr.email},
        )
    before = len(mailbox.messages)
    assert send_waiting() == {"sent": 0, "failed": 0}
    assert len(mailbox.messages) == before


def test_account_emails_about_security(make_account: MakeAccount, mailbox: Mailbox) -> None:
    account = make_account()
    body = {"current_password": PASSWORD, "new_password": "Another-Good-Password-7"}
    assert account.call("POST", "/auth/change-password", json=body).status_code == 204
    assert mailbox.messages[-1][:2] == (account.email, "Your password was changed")


def test_a_lost_security_email_does_not_undo_the_change(
    make_account: MakeAccount, monkeypatch: pytest.MonkeyPatch
) -> None:
    account = make_account()

    def no_broker(*_: Any, **__: Any) -> None:
        raise OperationalError

    monkeypatch.setattr(celery_app, "send_task", no_broker)
    body = {"current_password": PASSWORD, "new_password": "Another-Good-Password-7"}
    assert account.call("POST", "/auth/change-password", json=body).status_code == 204
    again = account.call("POST", "/auth/change-password", json=body)
    assert again.json()["error"]["code"] == "invalid_password"


# What the regular checks notice


def test_silent_and_faulty_computers(
    org: Org,  # noqa: F811
    new_client: MakeClient,
    owner_engine: Engine,
) -> None:
    silent = link(new_client, org.owner, org.employee("Silent"))
    faulty = link(new_client, org.owner, org.employee("Faulty"))
    gone = link(new_client, org.owner, org.employee("Gone"))
    link(new_client, org.owner, org.employee("Fine")).beat()
    faulty.beat(lost_events=3)
    last_seen(owner_engine, silent, timedelta(days=4))
    last_seen(owner_engine, gone, timedelta(days=40))
    check()
    check()
    found = [n for n in told(org.owner) if n["kind"] != "device_linked"]
    assert {n["title"] for n in found} == {
        "No contact with a computer of Silent",
        "Problem on a computer of Faulty",
    }
    assert len(found) == 2


def test_attendance_of_yesterday(
    org: Org,  # noqa: F811
    owner_engine: Engine,
    add_member: AddMember,
    make_account: MakeAccount,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    allow_everything(org.owner)
    lead = join(org, add_member, make_account, "supervisor")
    leela = org.employee("Leela Nair", hired_on=str(day(-9)))
    become(owner_engine, lead, "Leela Nair")
    team = create(org.owner, "/teams", name="Tier 1", lead_ids=[leela["id"]])["id"]
    org.employee("Ravi Kumar", team_id=team, hired_on=str(day(-9)))
    zone = ZoneInfo("UTC")
    # The morning after a Tuesday, which is a working day in the usual schedule.
    today = day()
    morning = today - timedelta(days=(today.weekday() - 2) % 7)

    class Clock(datetime):
        hour_now = 5

        @classmethod
        def now(cls, tz: Any = None) -> datetime:
            return datetime(morning.year, morning.month, morning.day, cls.hour_now, 30, tzinfo=zone)

    monkeypatch.setattr(checks, "datetime", Clock)
    attendance_summaries()
    assert told(org.owner) == [], "too early"
    Clock.hour_now = 8
    attendance_summaries()
    attendance_summaries()
    assert [n["text"].split(".")[0] for n in told(org.owner)] == ["2 people recorded no attendance"]
    assert [n["text"].split(".")[0] for n in told(lead)] == ["1 person recorded no attendance"]


def test_the_end_of_a_subscription_is_announced(
    make_account: MakeAccount,
    shop: Shop,  # noqa: F811
    owner_engine: Engine,
    mailbox: Mailbox,
) -> None:
    owner = make_account()
    check()
    assert told(owner) == []
    pass_time(owner_engine, shop, 12)
    check()
    check()
    assert [n["title"].split(" ends")[0] for n in told(owner)] == ["Your trial access"]
    send_waiting()
    assert "trial" in mailbox.messages[-1][1]
    pass_time(owner_engine, shop, 3)
    check()
    assert told(owner)[0]["title"] == "Your WorkPulse AI subscription has ended"
    assert len(told(owner)) == 2


def test_a_paid_subscription_that_renews_is_no_news(
    make_account: MakeAccount,
    shop: Shop,  # noqa: F811
    owner_engine: Engine,
) -> None:
    owner = make_account()
    buy(owner, shop)
    pass_time(owner_engine, shop, 29)
    check()
    assert told(owner) == []
    owner.call("POST", "/billing/cancel")
    check()
    assert len(told(owner, "subscription")) == 1


def test_a_support_request_reaches_the_administrators(
    make_account: MakeAccount,
    staff: Account,  # noqa: F811
    mailbox: Mailbox,
) -> None:
    owner = make_account()
    ask_support(staff, owner)
    found = told(owner, "support_access")
    assert len(found) == 1
    assert found[0]["path"] == "/app/support-access"
    assert send_waiting()["sent"] == 1
    assert mailbox.messages[-1][0] == owner.email


def test_old_messages_are_deleted(
    org: Org,  # noqa: F811
    new_client: MakeClient,
    owner_engine: Engine,
) -> None:
    link(new_client, org.owner, org.employee("One"))
    with owner_engine.begin() as conn:
        conn.execute(text("UPDATE notifications SET created_at = now() - interval '91 days'"))
    link(new_client, org.owner, org.employee("Two"))
    purge_notifications()
    assert [n["title"] for n in told(org.owner)] == ["New computer of Two"]


# Schedules


def plan(account: Account, kind: str = "attendance", **more: Any) -> Any:
    body = {"kind": kind, "format": "csv", "period": "day", **more}
    return account.call("POST", "/report-schedules", json=body)


def make_due(engine: Engine, days: int = 0) -> None:
    with engine.begin() as conn:
        conn.execute(
            text(
                "UPDATE report_schedules SET next_run_at ="
                " date_trunc('day', now(), 'UTC') - make_interval(days => :days)"
            ),
            {"days": days},
        )


def test_when_a_schedule_runs() -> None:
    kolkata = ZoneInfo("Asia/Kolkata")
    # Tuesday, 05:00 in Kolkata.
    now = datetime(2026, 12, 21, 23, 30, tzinfo=UTC)
    assert next_run("day", kolkata, 0, now) == datetime(2026, 12, 22, 0, 30, tzinfo=UTC)
    after = datetime(2026, 12, 22, 0, 30, tzinfo=UTC)
    assert next_run("day", kolkata, 0, after) == datetime(2026, 12, 23, 0, 30, tzinfo=UTC)
    assert next_run("week", kolkata, 0, now).astimezone(kolkata).date() == date(2026, 12, 28)
    assert next_run("week", kolkata, 6, now).astimezone(kolkata).date() == date(2026, 12, 27)
    assert next_run("month", kolkata, 0, now).astimezone(kolkata).date() == date(2027, 1, 1)
    # The clock changes in Berlin on 28 March 2027, and it is still six o'clock.
    berlin = ZoneInfo("Europe/Berlin")
    found = next_run("day", berlin, 0, datetime(2027, 3, 27, 12, tzinfo=UTC))
    assert found == datetime(2027, 3, 28, 4, tzinfo=UTC)

    assert days_before("day", date(2027, 1, 1)) == (date(2026, 12, 31), date(2026, 12, 31))
    assert days_before("week", date(2026, 12, 28)) == (date(2026, 12, 21), date(2026, 12, 27))
    assert days_before("month", date(2027, 3, 1)) == (date(2027, 2, 1), date(2027, 2, 28))


def test_a_scheduled_report(org: Org, owner_engine: Engine, mailbox: Mailbox) -> None:  # noqa: F811
    owner = org.owner
    org.employee("Ravi Kumar")
    created = plan(owner, period="week")
    assert created.status_code == 201, created.text
    assert run_schedules() == {"made": 0, "failed": 0}, "not yet"
    make_due(owner_engine, days=1)
    assert run_schedules() == {"made": 1, "failed": 0}
    assert run_schedules() == {"made": 0, "failed": 0}, "once"
    report = owner.call("GET", "/reports").json()[0]
    assert report["status"] == "ready"
    # The week before the day on which it was due, although it ran a day late.
    assert report["filters"]["first_day"] == str(day(-8))
    assert report["filters"]["last_day"] == str(day(-2))
    assert told(owner, "report_ready")[0]["title"] == "Your attendance report is ready"
    send_waiting()
    assert mailbox.messages[-1][0] == owner.email
    assert "Ravi" not in mailbox.messages[-1][2], "no data in the email"
    entries = owner.call("GET", "/audit-logs").json()["items"]
    made = next(e for e in entries if e["action"] == "report.created")
    assert made["details"]["scheduled"] is True

    schedule = owner.call("GET", "/report-schedules").json()[0]
    assert (schedule["last_error"], schedule["last_run_at"] is None) == (None, False)
    assert owner.call("DELETE", f"/report-schedules/{schedule['id']}").status_code == 204
    assert owner.call("GET", "/report-schedules").json() == []


def test_a_report_that_someone_asks_for_is_not_announced(org: Org) -> None:  # noqa: F811
    first = str(day(-1))
    body = {"kind": "attendance", "format": "csv", "first_day": first, "last_day": first}
    assert org.owner.call("POST", "/reports", json=body).status_code == 202
    assert told(org.owner) == []


def test_a_schedule_has_only_the_rights_of_its_owner_now(
    org: Org,  # noqa: F811
    owner_engine: Engine,
    add_member: AddMember,
    make_account: MakeAccount,
) -> None:
    hr = join(org, add_member, make_account, "hr_manager")
    assert plan(hr).status_code == 201
    assert plan(hr, "subscription").status_code == 403
    mine = hr.call("GET", "/report-schedules").json()[0]["id"]
    assert org.owner.call("GET", "/report-schedules").json() == []
    assert org.owner.call("DELETE", f"/report-schedules/{mine}").status_code == 404

    with owner_engine.begin() as conn:
        conn.execute(
            text("UPDATE roles SET permissions = ARRAY['reports.create'] WHERE key = 'hr_manager'")
        )
    make_due(owner_engine)
    assert run_schedules() == {"made": 0, "failed": 1}
    with owner_engine.begin() as conn:
        assert conn.scalar(text("SELECT last_error FROM report_schedules")) == "permission_denied"
        assert conn.scalar(text("SELECT count(*) FROM report_jobs")) == 0
        conn.execute(
            text("DELETE FROM organization_memberships WHERE organization_id = :org AND role_id IN"
                 " (SELECT id FROM roles WHERE key = 'hr_manager')"),
            {"org": org.owner.org_id},
        )  # fmt: skip
    make_due(owner_engine)
    assert run_schedules() == {"made": 0, "failed": 0}
    with owner_engine.connect() as conn:
        assert conn.scalar(text("SELECT count(*) FROM report_schedules")) == 0


def test_what_a_schedule_refuses(org: Org, make_account: MakeAccount) -> None:  # noqa: F811
    other = make_account(org="Other")
    foreign = create(other, "/teams", name="Theirs")["id"]
    assert plan(org.owner, team_id=foreign).status_code == 404
    assert plan(org.owner, format=None).status_code == 422
    assert plan(org.owner, "ai_summary").status_code == 422
    refused = plan(org.owner, "ai_summary", format=None)
    assert refused.json()["error"]["code"] == "ai_unavailable"
    for _ in range(20):
        assert plan(org.owner).status_code == 201
    assert plan(org.owner).json()["error"]["code"] == "too_many_schedules"


def test_a_scheduled_ai_summary_needs_the_consent_each_time(
    org: Org,  # noqa: F811
    stand: Stand,  # noqa: F811
    owner_engine: Engine,
) -> None:
    owner = org.owner
    org.employee("Ravi Kumar", hired_on=str(day(-9)))
    turn_on(owner)
    assert plan(owner, "ai_summary", format=None, period="week").status_code == 201
    stand.answers = [say("Everyone")]
    make_due(owner_engine)
    assert run_schedules() == {"made": 1, "failed": 0}
    assert len(stand.requests) == 1
    found = told(owner, "report_ready")
    assert len(found) == 1
    assert "AI summary" in found[0]["title"]

    owner.call("PATCH", "/ai/settings", json={"enabled": False})
    make_due(owner_engine)
    assert run_schedules() == {"made": 0, "failed": 1}
    assert len(stand.requests) == 1, "nothing was sent"
    assert owner.call("GET", "/report-schedules").json()[0]["last_error"] == "ai_disabled"
