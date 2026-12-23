import hashlib
import io
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx2 as httpx
import pytest
from botocore.exceptions import ClientError
from PIL import Image
from sqlalchemy import Engine, text
from sqlalchemy.exc import DBAPIError

from app.core.config import get_settings
from app.core.storage import Storage, get_storage
from app.worker.maintenance import purge_screenshots
from tests.conftest import Account
from tests.test_devices import Agent, link
from tests.test_employees import MakeAccount, MakeClient, Org, org  # noqa: F401
from tests.test_monitoring import accept, ago, change, day, default_policy
from tests.test_structure import create

ON = {
    "record_activity": True,
    "record_applications": True,
    "take_screenshots": True,
    "only_scheduled_hours": False,
}


@pytest.fixture(autouse=True, scope="module")
def _bucket() -> None:
    get_storage().create_bucket()


def picture(color: str = "teal", kind: str = "JPEG", size: tuple[int, int] = (320, 200)) -> bytes:
    data = io.BytesIO()
    Image.new("RGB", size, color).save(data, kind)
    return data.getvalue()


def describe(content: bytes, taken_at: datetime | None = None, **fields: Any) -> dict[str, Any]:
    now = datetime.now(UTC)
    return {
        "id": str(uuid.uuid4()),
        "sent_at": now.isoformat(),
        "taken_at": (taken_at or now).isoformat(),
        "sha256": hashlib.sha256(content).hexdigest(),
        "size_bytes": len(content),
        "width": 320,
        "height": 200,
        **fields,
    }


def put(upload: dict[str, Any], content: bytes, **headers: str) -> int:
    with httpx.Client(trust_env=False) as http:
        sent = http.put(upload["url"], content=content, headers={**upload["headers"], **headers})
        return int(sent.status_code)


def fetch(url: str) -> httpx.Response:
    with httpx.Client(trust_env=False) as http:
        return http.get(url)


def upload(agent: Agent, content: bytes, **fields: Any) -> tuple[str, dict[str, Any]]:
    """Take one image all the way into storage."""
    body = describe(content, **fields)
    allowed = agent.call("screenshots", body).json()
    assert allowed["status"] == "upload", allowed
    assert put(allowed, content) == 200
    stored = agent.call(f"screenshots/{body['id']}/stored")
    assert stored.json() == {"status": "stored"}
    return body["id"], allowed


def ready(org: Org, new_client: MakeClient, name: str = "Ravi Kumar", **more: Any) -> Agent:  # noqa: F811
    change(org.owner, default_policy(org.owner), **ON)
    return link(new_client, org.owner, org.employee(name, **more))


def listed(account: Account, **query: Any) -> Any:
    params = {"first_day": str(day(-40)), "last_day": str(day(1)), **query}
    response = account.call("GET", "/screenshots", params=params)
    assert response.status_code == 200, response.text
    return response.json()["items"]


def objects(prefix: str) -> list[str]:
    client = get_storage()._client
    found = client.list_objects_v2(Bucket=get_settings().s3_bucket, Prefix=prefix)
    return [item["Key"] for item in found.get("Contents", [])]


def test_a_screenshot_from_the_agent_to_a_viewer(
    org: Org,  # noqa: F811
    new_client: MakeClient,
) -> None:
    agent = ready(org, new_client)
    content = picture()
    shot, _ = upload(agent, content, program="Microsoft Excel")

    entry = listed(org.owner)[0]
    assert (entry["id"], entry["program"], entry["width"]) == (shot, "Microsoft Excel", 320)
    assert "url" not in entry
    assert "key" not in str(entry)
    kept = datetime.fromisoformat(entry["expires_at"]) - datetime.fromisoformat(entry["taken_at"])
    assert kept == timedelta(days=30)
    path = f"/screenshots/{shot}"
    assert org.owner.call("GET", path).json()["views"] == []

    opened = org.owner.call("POST", "/screenshots/open", json={"ids": [shot]}).json()
    image = fetch(opened["images"][0]["url"])
    assert (image.content, image.headers["content-type"]) == (content, "image/jpeg")
    assert "no-store" in image.headers["cache-control"]
    views = org.owner.call("GET", path).json()["views"]
    assert [view["viewer_name"] for view in views] == ["Test Person"]

    # The same request again changes nothing, and the address without its signature is useless.
    again = agent.call(f"screenshots/{shot}/stored")
    assert again.json() == {"status": "stored"}
    assert fetch(opened["images"][0]["url"].split("?")[0]).status_code == 403


def test_the_policy_and_the_employee_decide(org: Org, new_client: MakeClient) -> None:  # noqa: F811
    agent = link(new_client, org.owner, org.employee("Ravi Kumar"))
    body = describe(picture())
    assert agent.call("screenshots", body).json()["status"] == "discard"
    policy = change(org.owner, default_policy(org.owner), **ON)
    assert any(
        "picture of your screens about every 2 minutes" in x for x in policy["data_collected"]
    )
    assert agent.call("screenshots", body).json()["status"] == "discard"
    accept(agent)
    assert agent.call("screenshots", body).json()["status"] == "upload"

    change(org.owner, policy, take_screenshots=False)
    late = describe(picture())
    assert agent.call("screenshots", late).json()["status"] == "discard"
    old = change(org.owner, policy, take_screenshots=True)
    accept(agent)
    too_old = describe(picture(), taken_at=ago(days=old["screenshot_keep_days"] + 1))
    assert agent.call("screenshots", too_old).json()["status"] == "discard"


def test_the_program_needs_its_own_permission(org: Org, new_client: MakeClient) -> None:  # noqa: F811
    change(org.owner, default_policy(org.owner), **{**ON, "record_applications": False})
    agent = link(new_client, org.owner, org.employee("Ravi Kumar"))
    upload(agent, picture(), program="Microsoft Excel")
    assert listed(org.owner)[0]["program"] is None


def test_an_upload_address_accepts_only_the_described_image(
    org: Org,  # noqa: F811
    new_client: MakeClient,
) -> None:
    agent = ready(org, new_client)
    content = picture()
    body = describe(content)
    allowed = agent.call("screenshots", body).json()
    assert put(allowed, picture("red")) >= 400
    assert put(allowed, content + b"more") >= 400
    assert put(allowed, content, **{"Content-Type": "text/html"}) >= 400
    assert agent.call(f"screenshots/{body['id']}/stored").json() == {"status": "upload"}
    assert listed(org.owner) == []
    # A second request with other data cannot exchange the image.
    other = picture("red")
    swapped = agent.call("screenshots", {**describe(other), "id": body["id"]}).json()
    assert put(swapped, other) >= 400
    assert put(swapped, content) == 200


@pytest.mark.parametrize(
    "content",
    [
        picture(kind="PNG"),
        picture(size=(100, 100)),
        picture()[:-200],
        b"<script>alert(1)</script>" * 10,
        b"\xff\xd8\xff\xe0" + b"\0" * 500,
    ],
    ids=["png", "wrong size", "cut off", "html", "only a header"],
)
def test_what_is_not_the_described_jpeg_is_deleted(
    org: Org,  # noqa: F811
    new_client: MakeClient,
    content: bytes,
) -> None:
    agent = ready(org, new_client)
    body = describe(content)
    allowed = agent.call("screenshots", body).json()
    assert put(allowed, content) == 200
    assert agent.call(f"screenshots/{body['id']}/stored").json() == {"status": "discard"}
    assert listed(org.owner) == []
    assert objects(org.owner.org_id) == []


@pytest.mark.parametrize(
    "bad",
    [
        {"size_bytes": 50_000_000},
        {"width": 0},
        {"sha256": "x"},
        {"window_title": "Salary"},
        {"storage_key": "other/key.jpg"},
    ],
)
def test_bad_descriptions_are_refused(
    org: Org,  # noqa: F811
    new_client: MakeClient,
    bad: dict[str, Any],
) -> None:
    agent = ready(org, new_client)
    assert agent.call("screenshots", {**describe(picture()), **bad}).status_code == 422


def test_only_the_right_people_see_images(
    org: Org,  # noqa: F811
    new_client: MakeClient,
    make_account: MakeAccount,
) -> None:
    lead_record = org.employee("Leela Nair")
    team = create(org.owner, "/teams", name="Tier 1", lead_ids=[lead_record["id"]])["id"]
    inside = org.employee("Inside Person", team_id=team)
    agent = ready(org, new_client, "Outside Person")
    outside_shot, _ = upload(agent, picture())
    inside_agent = link(new_client, org.owner, inside)
    inside_shot, _ = upload(inside_agent, picture("red"))

    def open_one(account: Account, shot: str) -> int:
        answer = account.call("POST", "/screenshots/open", json={"ids": [shot]})
        return int(answer.status_code)

    # A manager of a team has no access by default.
    lead = org.join(lead_record, "team_manager")
    days = {"first_day": str(day(-1)), "last_day": str(day(1))}
    assert lead.call("GET", "/screenshots", params=days).status_code == 403
    assert open_one(lead, inside_shot) == 403
    roles = org.owner.call("GET", "/roles").json()
    role = next(r for r in roles if r["key"] == "team_manager")
    permissions = [*role["permissions"], "screenshots.read"]
    changed = org.owner.call("PATCH", f"/roles/{role['id']}", json={"permissions": permissions})
    assert changed.status_code == 200, changed.text
    assert [s["id"] for s in listed(lead)] == [inside_shot]
    assert open_one(lead, inside_shot) == 200
    assert open_one(lead, outside_shot) == 404
    assert lead.call("GET", f"/screenshots/{outside_shot}").status_code == 404
    assert lead.call("DELETE", f"/screenshots/{inside_shot}").status_code == 403

    stranger = make_account(org="Other")
    assert open_one(stranger, inside_shot) == 404
    assert stranger.call("DELETE", f"/screenshots/{inside_shot}").status_code == 404
    # Another device can neither confirm nor take over the image.
    assert agent.call(f"screenshots/{inside_shot}/stored").status_code == 404
    taken = agent.call("screenshots", {**describe(picture()), "id": inside_shot})
    assert taken.status_code == 409

    own = org.join(inside)
    mine = own.call("GET", "/employee/screenshots", params=days).json()["items"]
    assert [s["id"] for s in mine] == [inside_shot]
    opened = own.call("POST", "/employee/screenshots/open", json={"ids": [inside_shot]})
    assert fetch(opened.json()["images"][0]["url"]).status_code == 200
    seen = own.call("GET", f"/employee/screenshots/{inside_shot}").json()["views"]
    assert len(seen) == 2
    assert own.call("GET", f"/employee/screenshots/{outside_shot}").status_code == 404
    refused = own.call("POST", "/employee/screenshots/open", json={"ids": [outside_shot]})
    assert refused.status_code == 404


def test_deleting_removes_the_image_and_keeps_the_log(
    org: Org,  # noqa: F811
    new_client: MakeClient,
    owner_engine: Engine,
    app_engine: Engine,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    agent = ready(org, new_client)
    shot, _ = upload(agent, picture())
    org.owner.call("POST", "/screenshots/open", json={"ids": [shot]})
    assert len(objects(org.owner.org_id)) == 1

    def broken(*_: Any) -> None:
        raise ClientError({"Error": {"Code": "Down", "Message": ""}}, "DeleteObjects")

    with monkeypatch.context() as patch:
        patch.setattr(Storage, "delete", broken)
        assert org.owner.call("DELETE", f"/screenshots/{shot}").status_code == 503
    assert len(listed(org.owner)) == 1

    assert org.owner.call("DELETE", f"/screenshots/{shot}").status_code == 204
    assert (listed(org.owner), objects(org.owner.org_id)) == ([], [])
    log = org.owner.call("GET", "/audit-logs").json()["items"]
    assert log[0]["action"] == "screenshot.deleted"
    with owner_engine.connect() as conn:
        assert conn.scalar(text("SELECT count(*) FROM screenshot_views")) == 1
    with app_engine.connect() as conn, pytest.raises(DBAPIError, match="permission denied"):
        conn.execute(text("DELETE FROM screenshot_views"))


def test_retention_deletes_in_every_organization(
    org: Org,  # noqa: F811
    new_client: MakeClient,
    make_account: MakeAccount,
    owner_engine: Engine,
) -> None:
    agent = ready(org, new_client)
    upload(agent, picture(), taken_at=ago(days=8))
    fresh, _ = upload(agent, picture("red"), taken_at=ago(days=6))
    other = Org(make_account(org="Other"), org.mailbox, org.new_client)
    upload(ready(other, new_client), picture(), taken_at=ago(days=29))
    abandoned = describe(picture("blue"))
    assert put(agent.call("screenshots", abandoned).json(), picture("blue")) == 200
    purge_screenshots()
    assert len(listed(org.owner)) == 2
    assert len(objects(org.owner.org_id)) == 3

    # A shorter time also applies to images that exist already, and at once.
    change(org.owner, default_policy(org.owner), screenshot_keep_days=7)
    assert [s["id"] for s in listed(org.owner)] == [fresh]
    with owner_engine.begin() as conn:
        conn.execute(text("UPDATE screenshots SET created_at = now() - interval '25 hours'"))
        conn.execute(
            text("UPDATE screenshots SET expires_at = now() WHERE organization_id = :id"),
            {"id": other.owner.org_id},
        )
    assert purge_screenshots() == {"deleted": 3}
    assert len(objects(org.owner.org_id)) == 1
    assert objects(other.owner.org_id) == []
    assert [s["id"] for s in listed(org.owner)] == [fresh]


def test_screenshots_need_storage(org: Org, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    monkeypatch.setattr(get_settings(), "s3_access_key", None)
    policy = default_policy(org.owner)
    response = org.owner.call("PATCH", f"/policies/{policy['id']}", json=ON)
    assert response.json()["error"]["code"] == "storage_missing"


def test_agents_can_have_an_address_of_their_own(
    org: Org,  # noqa: F811
    new_client: MakeClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = get_settings()
    storage = str(settings.s3_endpoint_url)
    monkeypatch.setattr(settings, "agent_url", "https://agents.example.com/")
    monkeypatch.setattr(settings, "s3_agent_url", storage.replace("127.0.0.1", "localhost"))
    get_storage.cache_clear()
    try:
        employee = org.employee("Asha Rao")
        body = {"employee_id": employee["id"]}
        made = org.owner.call("POST", "/devices/enrollments", json=body).json()
        assert made["link"].startswith("https://agents.example.com/link-computer#token=")

        shot, allowed = upload(ready(org, new_client), picture())
        assert allowed["url"].startswith("http://localhost:")
        # People still open pictures at the usual address.
        opened = org.owner.call("POST", "/screenshots/open", json={"ids": [shot]}).json()
        assert opened["images"][0]["url"].startswith(storage)
        assert fetch(opened["images"][0]["url"]).status_code == 200
    finally:
        get_storage.cache_clear()
