"""Take parts of the running system away while a computer sends, and check that nothing is lost.

docker compose up -d --wait, then:
uv run --no-project --with httpx --with pyjwt python scripts/failure_check.py

It stops and starts the containers of this Compose project, and registers its own organization.
Never run it against a system that people use. It ends with 1 if a check fails.
"""

import argparse
import subprocess
import sys
import threading
import time
import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

import httpx
from security_check import (
    PASSWORD,
    ROOT,
    Account,
    check,
    failures,
    linked_computer,
)


def compose(*args: str, text: str | None = None) -> str:
    done = subprocess.run(  # noqa: S603
        ["docker", "compose", *args],
        cwd=ROOT,
        input=text,
        capture_output=True,
        text=True,
    )
    if done.returncode:
        raise SystemExit(f"docker compose {' '.join(args)}: {done.stderr}")
    return done.stdout


def eventually(what: Callable[[], bool], seconds: float = 45) -> bool:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        try:
            if what():
                return True
        except (httpx.HTTPError, KeyError):
            pass
        time.sleep(0.5)
    return False


class Computer(threading.Thread):
    """Sends a minute of work after the other. Like the agent, it repeats what was not confirmed."""

    def __init__(self, url: str, device_id: str, credential: str) -> None:
        super().__init__(daemon=True)
        self.path = f"/api/v1/devices/{device_id}/activity"
        self.web = httpx.Client(
            base_url=url, timeout=15, headers={"Authorization": f"Bearer {credential}"}
        )
        self.confirmed: list[str] = []
        self.refused: dict[object, int] = {}
        self.done = threading.Event()

    def run(self) -> None:
        moment = datetime.now(UTC) - timedelta(hours=20)
        while not self.done.is_set():
            span = {
                "id": str(uuid.uuid4()),
                "kind": "active",
                "started_at": moment.isoformat(),
                "ended_at": (moment + timedelta(minutes=1)).isoformat(),
            }
            while not self.send(span):
                time.sleep(0.5)
            self.confirmed.append(span["id"])
            moment += timedelta(minutes=1)
            time.sleep(0.6)

    def send(self, span: dict[str, str]) -> bool:
        body = {
            "sent_at": datetime.now(UTC).isoformat(),
            "activity": [span],
            "usage": [],
        }
        try:
            status: object = self.web.post(self.path, json=body).status_code
        except httpx.HTTPError as error:
            status = type(error).__name__
        if status == 200:
            return True
        self.refused[status] = self.refused.get(status, 0) + 1
        return False

    def goes_on(self) -> bool:
        before = len(self.confirmed)
        return eventually(lambda: len(self.confirmed) > before + 2)


class System:
    def __init__(self, url: str, mail: str) -> None:
        self.web = httpx.Client(base_url=url, timeout=20)
        self.mail = mail
        self.owner = Account(self.web, mail, "failure")
        policies = self.get("/policies").raise_for_status().json()
        self.web.patch(
            f"/api/v1/policies/{policies[0]['id']}",
            json={"record_activity": True, "only_scheduled_hours": False},
            headers=self.owner.headers(),
        ).raise_for_status()
        self.computer = Computer(url, *linked_computer(self.web, self.owner))

    def get(self, path: str) -> httpx.Response:
        return self.web.get(f"/api/v1{path}", headers=self.owner.headers())

    def post(self, path: str, body: dict[str, object]) -> httpx.Response:
        return self.web.post(f"/api/v1{path}", json=body, headers=self.owner.headers())

    def login(self) -> httpx.Response:
        return self.post(
            "/auth/login", {"email": self.owner.email, "password": PASSWORD}
        )

    def says_unavailable(self, name: str, answer: httpx.Response) -> None:
        fine = (
            answer.status_code == 503
            and answer.json()["error"]["code"] == "unavailable"
        )
        check(name, fine, f"{answer.status_code} {answer.text[:200]}")
        check(f"{name}: soon", answer.elapsed < timedelta(seconds=11), answer.elapsed)

    def works_again(self, name: str) -> None:
        check(
            f"{name}: people can sign in",
            eventually(lambda: self.login().status_code == 200),
        )
        check(
            f"{name}: the computer goes on",
            self.computer.goes_on(),
            self.computer.refused,
        )

    def ready(self) -> bool:
        ask = "import urllib.request as r; r.urlopen('http://127.0.0.1:8000/health/ready')"
        done = subprocess.run(  # noqa: S603
            ["docker", "compose", "exec", "-T", "api", "python", "-c", ask],
            cwd=ROOT, capture_output=True,
        )  # fmt: skip
        return done.returncode == 0


def database(system: System) -> None:
    compose("kill", "postgres")
    system.says_unavailable(
        "without the database, a page says so", system.get("/employees")
    )
    system.says_unavailable("without the database, nobody signs in", system.login())
    check("without the database, the API is not ready", not system.ready())
    check(
        "without the database, the web page opens", system.web.get("/login").is_success
    )
    compose("start", "postgres")
    system.works_again("the database is back after a crash")


def redis(system: System) -> None:
    compose("stop", "redis")
    system.says_unavailable("without Redis, sign-in stays closed", system.login())
    check(
        "without Redis, pages can be read", system.get("/employees").status_code == 200
    )
    compose("start", "redis")
    system.works_again("Redis is back")
    account = Account(system.web, system.mail, "after-redis")
    check("Redis is back: the worker sends emails again", bool(account.org))


def storage(system: System) -> None:
    compose("stop", "objectstore")
    check("without the storage, the computer goes on", system.computer.goes_on())
    report = new_report(system)
    time.sleep(5)  # The worker tries, and cannot store the file.
    compose("start", "objectstore")
    check(
        "the storage is back: a waiting report is made", report_is_made(system, report)
    )


def new_report(system: System) -> str:
    day = str(datetime.now(UTC).date())
    answer = system.post(
        "/reports",
        {"kind": "attendance", "format": "csv", "first_day": day, "last_day": day},
    )
    return str(answer.raise_for_status().json()["id"])


def report_is_made(system: System, report: str) -> bool:
    def made() -> bool:
        items = system.get("/reports").json()
        return any(item["id"] == report and item["status"] == "ready" for item in items)

    return eventually(made, 90)


def programs(system: System) -> None:
    compose("kill", "report-worker")
    report = new_report(system)
    compose("start", "report-worker")
    check(
        "a report that was asked for without a worker is made",
        report_is_made(system, report),
    )
    compose("kill", "api")
    time.sleep(1)
    status = system.web.get("/api/v1/billing/plans").status_code
    check("without the API, the gateway says so", status in (502, 503, 504), status)
    compose("start", "api")
    system.works_again("the API is back after a crash")


def nothing_lost(system: System) -> None:
    computer = system.computer
    computer.done.set()
    computer.join(30)
    rows = compose(
        "exec", "-T", "postgres", "psql", "-U", "postgres", "-qAt", "-d", "workpulse", "-c",
        f"SELECT id FROM activity_spans WHERE organization_id = '{uuid.UUID(system.owner.org)}'",
    ).split()  # fmt: skip
    missing = set(computer.confirmed) - set(rows)
    check(f"all {len(rows)} confirmed records are there", not missing, missing)
    check(
        "each record is there once",
        len(rows) == len(set(computer.confirmed)),
        len(rows),
    )
    print(f"     the computer had to repeat: {computer.refused}")
    wrong = {
        status
        for status in computer.refused
        if status in (400, 401, 403, 404, 409, 422, 500)
    }
    check("the computer was never told that its data is wrong", not wrong, wrong)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://localhost:8080")
    parser.add_argument(
        "--mail", default="http://localhost:8025", help="address of Mailpit"
    )
    given = parser.parse_args()
    system = System(given.url, given.mail)
    system.computer.start()
    try:
        for part in (database, redis, storage, programs):
            began = time.monotonic()
            part(system)
            print(f"     {time.monotonic() - began:.0f} s")
        nothing_lost(system)
    finally:
        compose("start", "postgres", "redis", "objectstore", "report-worker", "api")
    print(f"\n{len(failures)} checks failed." if failures else "\nAll checks passed.")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
