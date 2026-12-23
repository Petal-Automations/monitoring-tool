import http.server
import re
import threading
from collections.abc import Iterator
from pathlib import Path

import pytest

from app.core.config import get_settings
from app.devices import installer
from tests.conftest import Account
from tests.test_devices import enroll
from tests.test_employees import MakeAccount, MakeClient, Org, org  # noqa: F401

PROGRAM = b"MZ" + bytes(range(256)) * 3000


@pytest.fixture
def program(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "agent.exe"
    path.write_bytes(PROGRAM)
    monkeypatch.setattr(get_settings(), "agent_installer", str(path))
    return path


def link_for(account: Account, employee: str) -> str:
    body = {"employee_id": employee}
    return str(account.call("POST", "/devices/enrollments", json=body).json()["link"])


def token_of(link: str) -> str:
    return link.split("#token=")[1]


def test_the_file_links_its_computer(
    org: Org,  # noqa: F811
    new_client: MakeClient,
    program: Path,
) -> None:
    link = link_for(org.owner, org.employee("Ravi Kumar")["id"])
    ask = {"token": token_of(link)}
    answer = org.owner.call("POST", "/devices/setup-file", json=ask)
    assert answer.status_code == 200
    assert answer.headers["cache-control"] == "no-store"
    assert int(answer.headers["content-length"]) == len(answer.content)
    # The program itself is unchanged, and the link is behind it.
    assert answer.content == PROGRAM + installer.MARK + link.encode()

    # A second download is the same file, and does not end the first one.
    assert org.owner.call("POST", "/devices/setup-file", json=ask).content == answer.content
    assert enroll(new_client, token_of(link)).status_code == 201
    used = org.owner.call("POST", "/devices/setup-file", json=ask)
    assert (used.status_code, used.json()["error"]["code"]) == (400, "invalid_token")


def test_who_can_download(
    org: Org,  # noqa: F811
    make_account: MakeAccount,
    program: Path,
) -> None:
    person = org.employee("Ravi Kumar")
    ask = {"token": token_of(link_for(org.owner, person["id"]))}
    employee = org.join(person)
    assert employee.call("POST", "/devices/setup-file", json=ask).status_code == 403
    other = make_account("other@example.com")
    assert other.call("POST", "/devices/setup-file", json=ask).status_code == 400
    wrong = {"token": ask["token"][:-1] + ("a" if ask["token"][-1] != "a" else "b")}
    assert org.owner.call("POST", "/devices/setup-file", json=wrong).status_code == 400


def test_the_link_says_what_will_be_recorded(org: Org) -> None:  # noqa: F811
    body = {"employee_id": org.employee("Ravi Kumar")["id"]}
    made = org.owner.call("POST", "/devices/enrollments", json=body).json()
    assert (made["records_activity"], made["only_scheduled_hours"]) == (False, True)
    assert len(made["data_collected"]) == 3


class Release(http.server.BaseHTTPRequestHandler):
    content: bytes | None = PROGRAM
    asked = 0

    def do_GET(self) -> None:
        type(self).asked += 1
        self.send_response(200 if self.content else 404)
        self.end_headers()
        self.wfile.write(self.content or b"")

    def log_message(self, *_: object) -> None:
        pass


@pytest.fixture
def release(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[type[Release]]:
    """A stand-in for GitHub. It has no certificate, so the check for https steps aside."""
    Release.content, Release.asked = PROGRAM, 0
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Release)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    fetch = installer._fetch
    address = f"http://127.0.0.1:{server.server_port}/agent.exe"
    monkeypatch.setattr(installer, "_fetch", lambda _, path: fetch(address, path))
    monkeypatch.setattr(installer.tempfile, "gettempdir", lambda: str(tmp_path))
    monkeypatch.setattr(get_settings(), "agent_installer", None)
    yield Release
    server.shutdown()


def test_the_server_fetches_the_installer_once(
    org: Org,  # noqa: F811
    release: type[Release],
    tmp_path: Path,
) -> None:
    ask = {"token": token_of(link_for(org.owner, org.employee("Ravi Kumar")["id"]))}

    # Not published yet, and then something that is no program. Neither is kept.
    for content in (None, b"<html>Sign in</html>"):
        release.content = content
        answer = org.owner.call("POST", "/devices/setup-file", json=ask)
        assert (answer.status_code, answer.json()["error"]["code"]) == (503, "installer_missing")
        assert list(tmp_path.iterdir()) == []

    release.content, release.asked = PROGRAM, 0
    for _ in range(2):
        answer = org.owner.call("POST", "/devices/setup-file", json=ask)
        assert answer.content.startswith(PROGRAM + installer.MARK)
    assert release.asked == 1


def test_the_server_offers_the_version_in_this_repository() -> None:
    props = Path(__file__).parents[2] / "desktop-agent" / "Directory.Build.props"
    version = re.search(r"<Version>(.+)</Version>", props.read_text())
    assert version
    assert version.group(1) == installer.AGENT_VERSION
    assert installer.RELEASED.endswith(f"/agent-v{version[1]}/WorkPulseAgent-{version[1]}.exe")
