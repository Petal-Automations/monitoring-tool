"""Make a backup of the running system, restore it into a second one, and compare the two.

docker compose up -d --wait, then:
uv run --no-project --with httpx --with pyjwt python scripts/backup_check.py

The programs that write are stopped for some seconds, so that both sides can be compared exactly.
The second system is a Compose project of its own, and is removed at the end.
"""

import argparse
import hashlib
import os
import re
import subprocess
import sys
import tarfile
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path

import httpx
from security_check import PASSWORD, ROOT, Account, check, failures

WRITERS = ("scheduler", "worker", "report-worker", "ai-worker", "api")
SECOND = {
    "COMPOSE_PROJECT_NAME": "workpulse-restore",
    "COMPOSE_FILE": "compose.yaml:compose.second.yaml",
    "WP_PORT": "8090",
}
# The number of rows of each table, and a sum over their whole content that ignores the order.
CONTENT = """
SELECT format('SELECT %L, count(*), coalesce(sum(hashtextextended(t::text, 0)::numeric), 0) FROM %I t',
    tablename, tablename) FROM pg_tables WHERE schemaname = 'public' ORDER BY tablename \\gexec
"""
# What protects the data: rules for rows, rights of the roles, and functions.
PROTECTION = """
SELECT 'policy', tablename, policyname, cmd, qual, with_check FROM pg_policies
UNION ALL SELECT 'rows', relname, relrowsecurity::text, relforcerowsecurity::text, relowner::regrole::text,
    (SELECT string_agg(a::text, ' ' ORDER BY a::text) FROM unnest(relacl) a)
    FROM pg_class WHERE relnamespace = 'public'::regnamespace AND relkind = 'r'
UNION ALL SELECT 'function', proname, prosecdef::text, md5(prosrc), proowner::regrole::text,
    (SELECT string_agg(a::text, ' ' ORDER BY a::text) FROM unnest(proacl) a)
    FROM pg_proc WHERE pronamespace = 'public'::regnamespace AND prolang <> 13
UNION ALL SELECT 'index', tablename, indexname, indexdef, '', '' FROM pg_indexes WHERE schemaname = 'public'
UNION ALL SELECT 'constraint', conrelid::regclass::text, conname, pg_get_constraintdef(oid), '', ''
    FROM pg_constraint WHERE connamespace = 'public'::regnamespace
ORDER BY 1, 2, 3, 4;
"""


class Side:
    def __init__(self, env: dict[str, str]) -> None:
        self.env = {**os.environ, **env}

    def run(self, *command: str, text: str | None = None) -> str:
        done = subprocess.run(  # noqa: S603
            command, cwd=ROOT, env=self.env, input=text, capture_output=True, text=True
        )
        if done.returncode:
            raise SystemExit(f"{' '.join(command)}: {done.stderr}")
        return done.stdout

    def compose(self, *args: str, text: str | None = None) -> str:
        return self.run("docker", "compose", *args, text=text)

    def query(self, sql: str) -> list[str]:
        psql = "exec -T postgres psql -U postgres -d workpulse -qAt -v ON_ERROR_STOP=1"
        return self.compose(*psql.split(), text=sql).splitlines()

    def protection(self) -> set[str]:
        return {comparable(rule) for rule in self.query(PROTECTION)}


def comparable(rule: str) -> str:
    """PostgreSQL writes the same condition with other brackets and types after a restore."""
    return re.sub(r"::(text|character varying)|[()\[\]]", "", rule)


def files(archive: Path) -> dict[str, str]:
    with tarfile.open(archive) as opened:
        return {
            entry.name: hashlib.sha256(opened.extractfile(entry).read()).hexdigest()  # type: ignore[union-attr]
            for entry in opened
        }


def ask_for_report(web: httpx.Client, owner: Account) -> str:
    """So that there is at least one file to bring back."""
    day = str(datetime.now(UTC).date())
    body = {"kind": "attendance", "format": "csv", "first_day": day, "last_day": day}
    made = web.post(
        "/api/v1/reports", json=body, headers=owner.headers()
    ).raise_for_status()
    for _ in range(60):
        if (
            web.get("/api/v1/reports", headers=owner.headers()).json()[0]["status"]
            == "ready"
        ):
            return str(made.json()["id"])
        time.sleep(0.5)
    raise SystemExit("The report was not made.")


def works(owner: Account, report: str) -> None:
    """A person signs in to the restored system and opens their file."""
    with httpx.Client(base_url="http://localhost:8090", timeout=20) as web:
        login = web.post(
            "/api/v1/auth/login", json={"email": owner.email, "password": PASSWORD}
        )
        check("a person signs in with the old password", login.is_success, login.text)
        owner.token = login.raise_for_status().json()["access_token"]
        signed = web.post(f"/api/v1/reports/{report}/download", headers=owner.headers())
        file = web.get(signed.raise_for_status().json()["url"])
        check("the file of a report opens", file.is_success, file.status_code)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://localhost:8080")
    parser.add_argument(
        "--mail", default="http://localhost:8025", help="address of Mailpit"
    )
    given = parser.parse_args()
    first, second = Side({}), Side(SECOND)
    if second.compose("ps", "--all", "--quiet") or "workpulse-restore" in second.run(
        "docker", "volume", "ls", "--quiet"
    ):
        raise SystemExit(
            "There already is a system named workpulse-restore. Look at it first."
        )
    with httpx.Client(base_url=given.url, timeout=20) as web:
        owner = Account(web, given.mail, "backup")
        report = ask_for_report(web, owner)
    with tempfile.TemporaryDirectory() as folder:
        first.compose("stop", *WRITERS)
        try:
            began = time.monotonic()
            backup = Path(first.run("scripts/backup.sh", folder).split()[-1])
            size = sum(file.stat().st_size for file in backup.iterdir()) / 1e6
            print(
                f"     {time.monotonic() - began:.0f} s for a backup of {size:.1f} MB"
            )
            content, protection = first.query(CONTENT), first.protection()
        finally:
            first.compose("start", *WRITERS)
        try:
            began = time.monotonic()
            second.run("scripts/restore.sh", str(backup))
            print(f"     {time.monotonic() - began:.0f} s to restore it")
            restored = second.query(CONTENT)
            different = sorted(set(content) ^ set(restored))
            rows = sum(int(line.split("|")[1]) for line in content)
            check(
                f"{len(content)} tables with {rows:,} rows are equal",
                not different,
                different,
            )
            different = sorted(protection ^ second.protection())
            check(
                f"{len(protection)} rules and rights are equal",
                not different,
                different[:6],
            )
            again = Path(folder) / "again.tar"
            with again.open("wb") as target:
                subprocess.run(
                    "docker compose run --rm -T --no-deps api"
                    " python -m app.core.file_backup export".split(),
                    cwd=ROOT, env=second.env, stdout=target, stderr=subprocess.DEVNULL, check=True,
                )  # fmt: skip
            before, after = files(backup / "files.tar"), files(again)
            check(
                f"{len(before)} files are equal",
                bool(before) and before == after,
                len(after),
            )
            refused = subprocess.run(  # noqa: S603
                ["scripts/restore.sh", str(backup)],
                cwd=ROOT,
                env=second.env,
                capture_output=True,
            )
            check(
                "a system with data is not overwritten",
                refused.returncode == 1,
                refused,
            )
            second.compose("up", "-d", "--wait")
            works(owner, report)
        finally:
            second.compose("down", "--volumes")
    print(f"\n{len(failures)} checks failed." if failures else "\nAll checks passed.")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
