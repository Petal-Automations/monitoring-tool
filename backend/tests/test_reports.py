import csv
import io
from datetime import timedelta
from typing import Any

import pytest
from botocore.exceptions import EndpointConnectionError
from kombu.exceptions import OperationalError
from sqlalchemy import Engine, text

from app.core.storage import Storage, get_storage
from app.reports import files
from app.worker.celery_app import celery_app
from app.worker.maintenance import purge_reports
from tests.conftest import Account
from tests.test_devices import link
from tests.test_employees import MakeAccount, MakeClient, Org, org  # noqa: F401
from tests.test_monitoring import allow_everything, day, send, span, working_day, yesterday
from tests.test_screenshots import fetch, objects, picture, ready, upload
from tests.test_structure import create


@pytest.fixture(autouse=True, scope="module")
def _bucket() -> None:
    get_storage().create_bucket()


def ask(account: Account, kind: str, file_format: str = "csv", **more: Any) -> Any:
    first = str(day(-1))
    body = {"kind": kind, "format": file_format, "first_day": first, "last_day": first, **more}
    return account.call("POST", "/reports", json=body)


def make(account: Account, kind: str, file_format: str = "csv", **more: Any) -> dict[str, Any]:
    asked = ask(account, kind, file_format, **more)
    assert asked.status_code == 202, asked.text
    assert asked.json()["status"] == "waiting"
    listed = account.call("GET", "/reports").json()
    found: dict[str, Any] = next(r for r in listed if r["id"] == asked.json()["id"])
    return found


def download(account: Account, report: dict[str, Any]) -> Any:
    assert report["status"] == "ready", report
    signed = account.call("POST", f"/reports/{report['id']}/download")
    assert signed.status_code == 200, signed.text
    response = fetch(signed.json()["url"])
    assert response.status_code == 200
    return response


def rows(account: Account, kind: str, **more: Any) -> list[dict[str, str]]:
    content = download(account, make(account, kind, **more)).content.decode("utf-8-sig")
    return list(csv.DictReader(io.StringIO(content)))


@pytest.fixture
def filled(org: Org, new_client: MakeClient) -> Org:  # noqa: F811
    """Ravi, in a team led by Leela, and Outside, who is in no team."""
    allow_everything(org.owner)
    lead = org.employee("Leela Nair")
    team = create(org.owner, "/teams", name="Tier 1", lead_ids=[lead["id"]])["id"]
    people = (org.employee("Ravi Kumar", team_id=team), org.employee("Outside Person"))
    for person, name in zip(people, ("=Excel", "Word"), strict=True):
        agent = link(new_client, org.owner, person)
        working_day(agent)
        send(
            agent,
            usage=[
                span("application", yesterday("10:00"), 30, name=name),
                span("website", yesterday("10:00"), 15, name=f"{name.strip('=').lower()}.example"),
            ],
        )
    return org


def test_csv_reports_hold_the_same_numbers(filled: Org) -> None:
    owner = filled.owner
    found = {r["Employee"]: r for r in rows(owner, "attendance")}
    assert set(found) == {"Leela Nair", "Outside Person", "Ravi Kumar"}
    ravi = found["Ravi Kumar"]
    assert (ravi["Team"], ravi["Status"], ravi["First in"]) == ("Tier 1", "Present", "09:30")
    assert (ravi["Attendance (hours)"], ravi["Breaks (hours)"]) == ("8.5000", "1.0000")
    assert ravi["Worked (hours)"] == "7.3333"

    hours = {r["Employee"]: r for r in rows(owner, "working_hours")}
    assert hours["Ravi Kumar"]["Worked (hours)"] == "7.3333"
    active = {r["Employee"]: r for r in rows(owner, "active_idle")}
    assert active["Ravi Kumar"]["Active share (%)"] == "95.5"
    assert active["Leela Nair"]["Active share (%)"] == ""

    apps = rows(owner, "applications")
    # A spreadsheet must not run a program's name as a formula.
    assert {a["Application"] for a in apps} == {"'=Excel", "Word"}
    assert (apps[0]["Active time (hours)"], apps[0]["Share (%)"]) == ("0.5000", "50.0")
    assert apps[0]["Category"] == "Unclassified"
    assert {w["Website"] for w in rows(owner, "websites")} == {"excel.example", "word.example"}
    teams = rows(owner, "teams")
    assert [(t["Team"], t["Employees"]) for t in teams] == [("Tier 1", "1"), ("No team", "2")]
    assert rows(owner, "departments")[0]["Department"] == "No department"
    devices = rows(owner, "devices")
    assert {d["Employee"] for d in devices} == {"Outside Person", "Ravi Kumar"}

    create(owner, "/holidays", name="Festival", day=str(day(-1)))
    over = rows(owner, "overtime")
    assert [r["Overtime (hours)"] for r in over] == ["7.3333", "7.3333"]


@pytest.mark.parametrize("kind", ["attendance", "applications", "screenshots", "overtime"])
def test_pdf_reports(filled: Org, kind: str) -> None:
    # The last two characters are in no font of the PDF.
    changed = {"full_name": "தமிழ் செல்வி 日本"}
    person = filled.owner.call("GET", "/employees").json()["items"][0]
    path = f"/employees/{person['id']}"
    assert filled.owner.call("PATCH", path, json=changed).status_code == 200
    response = download(filled.owner, make(filled.owner, kind, "pdf"))
    assert response.content.startswith(b"%PDF-")
    assert response.headers["content-type"] == "application/pdf"
    name = f"workpulse_{kind}_{day(-1)}_{day(-1)}.pdf"
    assert response.headers["content-disposition"] == f'attachment; filename="{name}"'


def test_screenshot_report_lists_no_images(filled: Org, new_client: MakeClient) -> None:
    agent = ready(filled, new_client, "Shot Person")
    upload(agent, picture())
    days = {"first_day": str(day(-1)), "last_day": str(day(1))}
    found = rows(filled.owner, "screenshots", **days)
    assert [(r["Employee"], r["Times viewed"]) for r in found] == [("Shot Person", "0")]


def test_a_report_holds_only_what_its_reader_may_see(filled: Org) -> None:
    people = filled.owner.call("GET", "/employees").json()["items"]
    leela = next(p for p in people if p["full_name"] == "Leela Nair")
    outside = next(p for p in people if p["full_name"] == "Outside Person")
    lead = filled.join(leela, "team_manager")
    for kind in ("attendance", "working_hours", "active_idle", "devices"):
        assert {r["Employee"] for r in rows(lead, kind)} == {"Ravi Kumar"}, kind
    assert [a["Application"] for a in rows(lead, "applications")] == ["'=Excel"]
    assert rows(lead, "attendance", employee_id=outside["id"]) == []
    assert ask(lead, "screenshots").status_code == 403

    # Reports are personal, also towards an owner.
    mine = make(lead, "attendance")
    theirs = f"/reports/{mine['id']}"
    assert filled.owner.call("GET", "/reports").json() == []
    assert filled.owner.call("POST", f"{theirs}/download").status_code == 404
    assert filled.owner.call("DELETE", theirs).status_code == 404

    # After a change of teams, an old file is closed.
    team = filled.owner.call("GET", "/teams").json()[0]["id"]
    changed = filled.owner.call("PATCH", f"/teams/{team}", json={"lead_ids": []})
    assert changed.status_code == 200, changed.text
    refused = lead.call("POST", f"{theirs}/download")
    assert (refused.status_code, refused.json()["error"]["code"]) == (403, "scope_changed")
    assert rows(lead, "attendance") == []


def test_rights_are_checked_again_when_the_report_is_made(
    filled: Org, monkeypatch: pytest.MonkeyPatch, owner_engine: Engine
) -> None:
    people = filled.owner.call("GET", "/employees").json()["items"]
    lead = filled.join(next(p for p in people if p["full_name"] == "Leela Nair"), "team_manager")
    waiting: list[Any] = []
    with monkeypatch.context() as patch:
        patch.setattr(celery_app, "send_task", lambda name, args, **_: waiting.append(args))
        assert make(lead, "attendance")["status"] == "waiting"
    with owner_engine.begin() as conn:
        conn.execute(
            text("UPDATE roles SET permissions = '{reports.create}' WHERE key = 'team_manager'")
        )
    celery_app.tasks["reports.make"].apply(args=waiting[0], throw=True)
    report = lead.call("GET", "/reports").json()[0]
    assert (report["status"], report["error"]) == ("failed", "permission_denied")
    assert lead.call("POST", f"/reports/{report['id']}/download").status_code == 409


def test_failures_are_told(filled: Org, monkeypatch: pytest.MonkeyPatch) -> None:
    owner = filled.owner
    with monkeypatch.context() as patch:
        patch.setattr(files, "MAX_CSV_ROWS", 2)
        report = make(owner, "attendance")
        assert (report["status"], report["error"]) == ("failed", "too_many_rows")

    def no_broker(*_: Any, **__: Any) -> None:
        raise OperationalError("down")

    with monkeypatch.context() as patch:
        patch.setattr(celery_app, "send_task", no_broker)
        report = make(owner, "attendance")
        assert (report["status"], report["error"]) == ("failed", "unavailable")
    assert owner.call("DELETE", f"/reports/{report['id']}").status_code == 204
    assert ask(owner, "attendance", last_day=str(day(-3))).status_code == 422
    assert ask(owner, "attendance", first_day=str(day(-500))).status_code == 422
    assert ask(owner, "devices", first_day=str(day(-3))).status_code == 422
    assert ask(owner, "secrets").status_code == 422


def test_files_end(
    filled: Org, owner_engine: Engine, make_account: MakeAccount, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = filled.owner
    prefix = f"organizations/{owner.org_id}/reports/"
    first, second = make(owner, "attendance"), make(owner, "teams")
    assert len(objects(prefix)) == 2
    assert owner.call("DELETE", f"/reports/{first['id']}").status_code == 204
    assert len(objects(prefix)) == 1
    stranger = make_account(org="Other")
    assert stranger.call("POST", f"/reports/{second['id']}/download").status_code == 404
    with monkeypatch.context() as patch:
        patch.setattr(celery_app, "send_task", lambda *_, **__: None)
        lost = make(owner, "teams")
        assert owner.call("DELETE", f"/reports/{lost['id']}").status_code == 409

    with owner_engine.begin() as conn:
        conn.execute(
            text("UPDATE report_jobs SET expires_at = now() WHERE id = :id"), {"id": second["id"]}
        )
        conn.execute(
            text("UPDATE report_jobs SET created_at = now() - :age WHERE id = :id"),
            {"id": lost["id"], "age": timedelta(hours=3)},
        )
    assert owner.call("POST", f"/reports/{second['id']}/download").status_code == 404
    assert purge_reports()["deleted"] == 1
    assert objects(prefix) == []
    left = owner.call("GET", "/reports").json()
    assert [(r["status"], r["error"]) for r in left] == [("failed", "took_too_long")]
    log = owner.call("GET", "/audit-logs?page_size=100").json()["items"]
    actions = {entry["action"] for entry in log}
    assert {"report.created", "report.deleted"} <= actions


def test_downloads_are_logged_and_requests_limited(
    filled: Org, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = filled.owner
    download(owner, make(owner, "teams"))
    entry = owner.call("GET", "/audit-logs").json()["items"][0]
    assert (entry["action"], entry["details"]["kind"]) == ("report.downloaded", "teams")
    monkeypatch.setattr(celery_app, "send_task", lambda *_, **__: None)
    codes = {ask(owner, "teams").status_code for _ in range(30)}
    assert codes == {202, 429}


@pytest.mark.parametrize(("times", "status"), [(2, "ready"), (99, "failed")])
def test_a_report_waits_for_the_storage(
    filled: Org, monkeypatch: pytest.MonkeyPatch, times: int, status: str
) -> None:
    store, tried = Storage.put_file, []

    def sometimes(*args: Any, **more: Any) -> None:
        tried.append(1)
        if len(tried) <= times:
            raise EndpointConnectionError(endpoint_url="http://storage.example")
        store(*args, **more)

    monkeypatch.setattr(Storage, "put_file", sometimes)
    assert make(filled.owner, "attendance")["status"] == status
    assert len(tried) == min(times + 1, 7)
