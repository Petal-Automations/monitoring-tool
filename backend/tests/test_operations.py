import re
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pyrage
import pytest
import sentry_sdk
from sqlalchemy import Engine, text
from sqlalchemy.exc import OperationalError

from app.core import error_tracking
from app.core.config import get_settings
from app.core.storage import get_storage
from app.health import platform
from app.worker.backup import Backups
from tests.test_employees import MakeClient, Org, org  # noqa: F401
from tests.test_screenshots import ready


@pytest.fixture(autouse=True)
def _fresh_numbers(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(platform, "KEEP_SECONDS", 0)


def measured(client: Any) -> dict[str, float]:
    lines = re.findall(r"^(workpulse_\S+) (\S+)$", client.get("/metrics").text, re.MULTILINE)
    return {name: float(value) for name, value in lines}


def test_numbers_for_the_monitoring(
    client: Any,
    org: Org,  # noqa: F811
    new_client: MakeClient,
    owner_engine: Engine,
) -> None:
    def seen(age: int, waiting: int = 0) -> dict[str, float]:
        with owner_engine.begin() as conn:
            conn.execute(
                text(
                    "UPDATE devices SET pending_events = :n,"
                    " last_seen_at = now() - CAST(:age AS interval)"
                ),
                {"age": timedelta(seconds=age), "n": waiting},
            )
        return measured(client)

    ready(org, new_client)
    now = seen(0)
    assert (now["workpulse_computers_online"], now["workpulse_computers_silent"]) == (1, 0)
    assert now['workpulse_part_up{part="database"}'] == 1
    assert now['workpulse_part_up{part="redis"}'] == 1
    assert now['workpulse_queue_waiting{queue="default"}'] == 0
    assert 0 < now["workpulse_database_connections"] < now["workpulse_database_connections_max"]
    assert 'workpulse_job_problem{task="maintenance.erase"}' in now
    assert seen(0, 501)["workpulse_computers_behind"] == 1
    silent = seen(300)
    assert (silent["workpulse_computers_online"], silent["workpulse_computers_silent"]) == (0, 1)
    # A computer that has been away since yesterday is nothing to be told about.
    assert seen(86400)["workpulse_computers_silent"] == 0


def test_the_numbers_say_when_the_database_is_away(
    client: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def down(_: Any) -> None:
        raise OperationalError("SELECT", {}, Exception("down"))

    monkeypatch.setattr(platform, "_database", down)
    now = measured(client)
    assert now['workpulse_part_up{part="database"}'] == 0
    assert now['workpulse_part_up{part="redis"}'] == 1


@pytest.fixture
def reported(monkeypatch: pytest.MonkeyPatch) -> Iterator[list[Any]]:
    events: list[Any] = []

    class Kept(sentry_sdk.transport.Transport):
        def capture_envelope(self, envelope: Any) -> None:
            events.append(envelope.get_event())

    start = sentry_sdk.init
    monkeypatch.setattr(sentry_sdk, "init", lambda **more: start(transport=Kept(), **more))
    address = type(get_settings().jwt_secret)("https://key@errors.example.com/1")
    monkeypatch.setattr(get_settings(), "error_tracking_url", address)
    error_tracking.start_error_tracking("test")
    yield events
    start()


def test_reported_errors_hold_no_data(reported: list[Any]) -> None:
    def fail(name: str) -> None:
        raise ValueError(f"cannot use {name}")

    try:
        fail("Ravi Kumar")
    except ValueError as error:
        sentry_sdk.set_user({"email": "ravi@example.com"})
        sentry_sdk.capture_exception(error)
    [event] = reported
    assert event["exception"]["values"][-1]["type"] == "ValueError"
    assert event["exception"]["values"][-1]["stacktrace"]["frames"][-1]["function"] == "fail"
    assert "ravi" not in str(event).lower()


def test_backups_are_encrypted_and_old_ones_deleted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    s = get_settings()
    get_storage().create_bucket()
    assert s.s3_access_key
    assert s.s3_secret_key
    identity = pyrage.x25519.Identity.generate()
    for name, value in {
        "BUCKET": s.s3_bucket,
        "ENDPOINT_URL": s.s3_endpoint_url,
        "ACCESS_KEY": s.s3_access_key.get_secret_value(),
        "SECRET_KEY": s.s3_secret_key.get_secret_value(),
        "RECIPIENT": str(identity.to_public()),
        "KEEP_DAYS": "30",
    }.items():
        monkeypatch.setenv(f"WP_BACKUP_{name}", str(value))
    dump = tmp_path / "database.dump"
    dump.write_bytes(b"names and times")
    backups, now = Backups(), datetime.now(UTC)
    storage = get_storage()
    storage.delete(list(backups.keys()))

    old = backups.send(dump, now - timedelta(days=60))
    # The last backup stays, however old it is.
    assert backups.prune(now) == []
    new = backups.send(dump, now)
    stored = storage.read(new, limit=10_000)
    assert stored
    assert stored.startswith(b"age-encryption.org/v1")
    assert b"names" not in stored
    assert backups.prune(now) == [old]
    assert list(backups.keys()) == [new]

    with pytest.raises(SystemExit, match="IDENTITY"):
        backups.fetch(new, tmp_path / "back")
    monkeypatch.setenv("WP_BACKUP_IDENTITY", str(identity))
    Backups().fetch(new, tmp_path / "back")
    assert (tmp_path / "back").read_bytes() == b"names and times"

    dump.write_bytes(b"")
    with pytest.raises(SystemExit, match="is empty"):
        backups.send(dump, now)
