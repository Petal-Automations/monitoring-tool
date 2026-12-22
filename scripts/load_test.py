"""Measure how many computers one API process serves, and how fast pages are with much data.

export WP_PORT=8090 COMPOSE_PROJECT_NAME=workpulse-load COMPOSE_FILE=compose.yaml:compose.load.yaml
docker compose up -d --wait
uv run --no-project --with httpx --with pyjwt python scripts/load_test.py
docker compose down --volumes

It fills the database of that system with an invented organization. The computers send what the real
agent sends: a heartbeat and a batch of recorded times each minute.
"""

import argparse
import asyncio
import statistics
import subprocess
import sys
import time
import uuid
from collections.abc import Awaitable, Callable
from datetime import UTC, date, datetime, timedelta

import httpx
from security_check import COMPUTER, ROOT, Account

FILL = """
\\set ON_ERROR_STOP on
SET synchronous_commit = off;
-- The rows fit together by construction, and checking millions of references takes minutes.
SET session_replication_role = replica;
CREATE TEMP TABLE people AS
    SELECT n, gen_random_uuid() AS employee, gen_random_uuid() AS device
    FROM generate_series(1, {employees}) n;
INSERT INTO teams (id, organization_id, name)
    SELECT gen_random_uuid(), '{org}', 'Team ' || n FROM generate_series(1, 10) n;
INSERT INTO employees (id, organization_id, full_name, work_email, status, team_id, hired_on)
    SELECT employee, '{org}', 'Person ' || n, 'p' || n || '@example.com', 'active',
        (SELECT id FROM teams WHERE organization_id = '{org}' AND name = 'Team ' || (n % 10 + 1)),
        current_date - 400
    FROM people;
INSERT INTO devices (id, organization_id, employee_id, name, os_version, agent_version,
        notice_version, last_seen_at, clock_skew_seconds, pending_events, lost_events,
        accepted_kinds, notice_waiting, stopped)
    SELECT device, '{org}', employee, 'PC-' || n, 'Windows 11', '1.0.0', 'x', now(), 0, 0, 0,
        '{{activity,application,website}}', false, false FROM people;
INSERT INTO device_credentials (id, organization_id, device_id, token_hash, first_used_at)
    SELECT gen_random_uuid(), '{org}', device,
        encode(sha256(convert_to('{org}.load-' || n, 'UTF8')), 'hex'), now() FROM people;
-- Eight hours on each day: a program or website for 90 seconds each, and 5 minutes of activity.
INSERT INTO activity_spans (organization_id, device_id, id, employee_id, kind, started_at, ended_at)
    SELECT '{org}', device, gen_random_uuid(), employee,
        CASE WHEN i % 12 = 0 THEN 'idle' ELSE 'active' END,
        d + interval '9 hours' + i * interval '5 minutes',
        d + interval '9 hours' + (i + 1) * interval '5 minutes'
    FROM generate_series(current_date - {days}, current_date - 1, interval '1 day') d,
        people, generate_series(0, 95) i;
INSERT INTO usage_spans
        (organization_id, device_id, id, employee_id, kind, name, started_at, ended_at)
    SELECT '{org}', device, gen_random_uuid(), employee,
        CASE WHEN i % 3 = 0 THEN 'website' ELSE 'application' END,
        CASE WHEN i % 3 = 0 THEN 'site' || (i * n) % 60 || '.example'
             ELSE 'Program ' || (i * n) % 40 END,
        d + interval '9 hours' + i * interval '90 seconds',
        d + interval '9 hours' + (i + 1) * interval '90 seconds'
    FROM generate_series(current_date - {days}, current_date - 1, interval '1 day') d,
        people, generate_series(0, 319) i;
-- The summaries for each day, which the server keeps while the computers send.
INSERT INTO daily_usage (organization_id, employee_id, day, kind, name, seconds, browsing_seconds)
    SELECT organization_id, employee_id, started_at::date, kind, name, count(*) * 90, 0
    FROM usage_spans WHERE organization_id = '{org}' GROUP BY 1, 2, 3, 4, 5;
INSERT INTO attendance_records (organization_id, employee_id, day, first_in, last_out,
        active_seconds, idle_seconds, break_seconds, late_seconds)
    SELECT organization_id, employee_id, started_at::date, min(started_at), max(ended_at),
        300 * count(*) FILTER (WHERE kind = 'active'), 300 * count(*) FILTER (WHERE kind = 'idle'),
        0, 0
    FROM activity_spans WHERE organization_id = '{org}' GROUP BY 1, 2, 3;
ANALYZE;
SELECT 'device ' || n || ' ' || device FROM people ORDER BY n;
"""


def fill(org: str, employees: int, days: int) -> list[str]:
    done = subprocess.run(
        "docker compose exec -T postgres psql -U postgres -qAt -d workpulse".split(),
        input=FILL.format(org=org, employees=employees, days=days),
        cwd=ROOT, capture_output=True, text=True,
    )  # fmt: skip
    if done.returncode:
        raise SystemExit(done.stderr)
    return [line.split()[2] for line in done.stdout.splitlines() if line.startswith("device ")]


def summary(name: str, seconds: list[float]) -> str:
    cuts = statistics.quantiles(seconds, n=100) if len(seconds) > 1 else seconds * 99
    return f"{name}: median {cuts[49] * 1000:.0f} ms, 95 of 100 within {cuts[94] * 1000:.0f} ms"


async def computers(
    url: str, org: str, devices: list[str], *, at_once: int, seconds: int
) -> tuple[float, int]:
    """As many minutes of computers as fit, with `at_once` requests open all the time."""
    taken: dict[str, list[float]] = {"heartbeat": [], "activity": []}
    failed = 0
    stop = time.monotonic() + seconds
    minutes = iter(range(10**9))
    midnight = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    yesterday = midnight - timedelta(hours=15)

    async with httpx.AsyncClient(
        base_url=url, timeout=30, limits=httpx.Limits(max_connections=at_once)
    ) as web:

        async def one_computer() -> None:
            nonlocal failed
            while time.monotonic() < stop:
                turn = next(minutes)
                number = turn % len(devices)
                bearer = {"Authorization": f"Bearer {org}.load-{number + 1}"}
                now = datetime.now(UTC)
                # Added to the full day of yesterday, because each batch adds up its whole day again.
                end = yesterday + timedelta(minutes=turn // len(devices) % 480)
                span = {
                    "started_at": (end - timedelta(seconds=60)).isoformat(),
                    "ended_at": end.isoformat(),
                }
                here = {"activity": "active", "since": now.isoformat(), "program": f"P{turn % 7}"}
                usage = [
                    {"id": str(uuid.uuid4()), "kind": "application", "name": f"P{i}", **span}
                    for i in range(2)
                ]
                for action, body in (
                    ("activity", {
                        "sent_at": now.isoformat(),
                        "activity": [{"id": str(uuid.uuid4()), "kind": "active", **span}],
                        "usage": usage,
                    }),
                    ("heartbeat", {"sent_at": now.isoformat(), **COMPUTER, "now": here}),
                ):  # fmt: skip
                    began = time.monotonic()
                    answer = await web.post(
                        f"/api/v1/devices/{devices[number]}/{action}", json=body, headers=bearer
                    )
                    taken[action].append(time.monotonic() - began)
                    if answer.status_code >= 400:
                        failed += 1
                        if failed == 1:
                            print("first failure:", action, answer.status_code, answer.text[:300])

        await asyncio.gather(*(one_computer() for _ in range(at_once)))
    for action, values in taken.items():
        print("  " + summary(action, values))
    return len(taken["heartbeat"]) / seconds, failed


def pages(web: httpx.Client, owner: Account, days: int) -> float:
    today = date.today()  # noqa: DTZ011
    period = {
        "first_day": str(today - timedelta(days=days)),
        "last_day": str(today - timedelta(days=1)),
    }
    slowest = 0.0
    for name, path, query in (
        ("live page", "/live", {}),
        ("employees", "/employees", {}),
        ("attendance of a day", "/attendance", {"day": period["last_day"]}),
        (f"attendance of {days} days", "/analytics/attendance", period),
        (f"programs of {days} days", "/analytics/usage", {**period, "kind": "application"}),
    ):
        seconds = []
        for _ in range(5):
            began = time.monotonic()
            answer = web.get(f"/api/v1{path}", params=query, headers=owner.headers())
            seconds.append(time.monotonic() - began)
            if answer.status_code != 200:
                raise SystemExit(f"{path}: {answer.status_code} {answer.text[:300]}")
        print(f"  {name}: first {seconds[0]:.2f} s, then {statistics.median(seconds[1:]):.2f} s")
        slowest = max(slowest, *seconds)
    return slowest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://localhost:8090")
    parser.add_argument("--mail", default="http://localhost:8026")
    parser.add_argument("--employees", type=int, default=300)
    parser.add_argument("--days", type=int, default=30)
    parser.add_argument("--seconds", type=int, default=20)
    parser.add_argument("--at-once", type=int, default=20)
    given = parser.parse_args()
    with httpx.Client(base_url=given.url, timeout=60) as web:
        owner = Account(web, given.mail, "load")
        policies = web.get("/api/v1/policies", headers=owner.headers()).raise_for_status().json()
        policy = {"record_activity": True, "record_applications": True, "record_websites": True}
        web.patch(
            f"/api/v1/policies/{policies[0]['id']}",
            json={**policy, "only_scheduled_hours": False},
            headers=owner.headers(),
        ).raise_for_status()
        began = time.monotonic()
        devices = fill(owner.org, given.employees, given.days)
        rows = given.employees * given.days * 416
        print(
            f"{rows:,} recorded times of {given.employees} people, "
            f"written in {time.monotonic() - began:.0f} s"
        )
        print("Pages:")
        slowest = pages(web, owner, given.days)
        print(f"Computers, {given.at_once} requests at once:")
        served, failed = asyncio.run(
            computers(given.url, owner.org, devices, at_once=given.at_once, seconds=given.seconds)
        )
        print(
            f"  {served:.0f} a second, so one API process serves about {served * 60:,.0f} computers"
        )
        print(f"  {failed} failed requests")
        print("Pages while the computers send:")

        async def both() -> None:
            load: Callable[..., Awaitable[object]] = computers
            await asyncio.gather(
                load(given.url, owner.org, devices, at_once=4, seconds=10),
                asyncio.to_thread(pages, web, owner, given.days),
            )

        asyncio.run(both())
    return 1 if failed or slowest > 10 else 0


if __name__ == "__main__":
    sys.exit(main())
