"""Use a system that scripts/install-server.sh put on this computer with the address localhost.

sudo scripts/install-server.sh localhost, then as root:
uv run --no-project --with httpx --with pyjwt python scripts/server_check.py

Run it again after the script ran again: it then checks that the first account is still there.
"""

import json
import re
import ssl
import subprocess
import sys
import tempfile
from pathlib import Path

import httpx
from backup_check import ask_for_report
from failure_check import Computer
from security_check import PASSWORD, Account, check, failures, linked_computer

FOLDER = Path("/opt/workpulse")
SITE = "https://localhost"
BEFORE = Path(tempfile.gettempdir()) / "server-check-account"


def compose(*args: str) -> str:
    return subprocess.run(  # noqa: S603
        ["docker", "compose", *args], cwd=FOLDER, check=True, capture_output=True, text=True
    ).stdout


def main() -> int:
    env = dict(re.findall(r"^(\w+)=(.*)$", (FOLDER / ".env").read_text(), re.MULTILINE))
    # Caddy signs for localhost itself. On a real server, a public authority does.
    root = compose("exec", "-T", "entrance", "cat", "/data/caddy/pki/authorities/local/root.crt")
    trust = ssl.create_default_context(cadata=root)
    mail = httpx.Client(base_url=f"{SITE}:8025", auth=("mail", env["WP_MAIL_PASSWORD"]), verify=trust)
    httpx.get = mail.get  # type: ignore[assignment]  # The helpers read the emails with it.

    with httpx.Client(base_url=SITE, timeout=30, verify=trust) as web:
        if BEFORE.exists():
            given = {"email": BEFORE.read_text(), "password": PASSWORD}
            check("the account from before can sign in", web.post("/api/v1/auth/login", json=given).is_success)

        owner = Account(web, "", "server")
        BEFORE.write_text(owner.email)
        check("an account is confirmed through the page with the emails", True)
        check("the sign-in is kept for https only", "secure" in owner.cookie.lower(), owner.cookie)

        report = ask_for_report(web, owner)
        signed = web.post(f"/api/v1/reports/{report}/download", headers=owner.headers()).json()["url"]
        check("a file has the public address", signed.startswith(f"{SITE}/"), signed.split("?")[0])
        check("a file opens", web.get(signed).is_success)

        device, credential = linked_computer(web, owner)
        computer = Computer(SITE, device, credential)
        computer.web = httpx.Client(
            base_url=SITE, verify=trust, headers={"Authorization": f"Bearer {credential}"}
        )
        computer.start()
        check("a linked computer sends its records", computer.goes_on(), computer.refused)
        computer.done.set()

        web.post(
            "/api/v1/auth/login",
            json={"email": owner.email, "password": PASSWORD},
            headers={"X-Forwarded-For": "203.0.113.9"},
        ).raise_for_status()
        sessions = web.get("/api/v1/auth/sessions", headers=owner.headers()).json()
        seen = {s["ip_address"] for s in sessions}
        entrance = json.loads(
            subprocess.run(  # noqa: S603
                ["docker", "inspect", *compose("ps", "-q", "entrance").split()],
                check=True, capture_output=True, text=True,
            ).stdout
        )[0]["NetworkSettings"]["Networks"].values()  # fmt: skip
        inside = {n["IPAddress"] for n in entrance}
        check("nobody can choose their address", "203.0.113.9" not in seen, seen)
        check("the server sees the visitor, and not its own entrance", not seen & inside, seen)

        for path in ("/metrics", "/health/ready"):
            check(f"{path} is not public", web.get(path).status_code == 404)

    with httpx.Client(verify=trust) as stranger:
        check("the emails need a password", stranger.get(f"{SITE}:8025/api/v1/messages").status_code == 401)
        plain = stranger.get("http://localhost/login")
        check("http leads to https", plain.headers.get("location", "").startswith(SITE), plain.headers)

    ports = set()
    for line in compose("ps", "--format", "json").splitlines():
        ports |= {p["PublishedPort"] for p in json.loads(line)["Publishers"] or [] if p["PublishedPort"]}
    check("only the entrance is open", ports == {80, 443, 8025}, ports)
    check(".env is readable only for the administrator", (FOLDER / ".env").stat().st_mode & 0o077 == 0)
    print(f"\n{len(failures)} failed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
