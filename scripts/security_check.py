"""Attack the running system the way an outsider or a curious customer would.

docker compose up -d --wait, then: uv run --no-project --with httpx --with pyjwt \
    --with "schemathesis>=4.36" python scripts/security_check.py

It registers organizations of its own and sends thousands of wrong requests. Never run it against
a system with real data. It ends with 1 if a check fails.
"""

import argparse
import base64
import hmac
import json
import re
import struct
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import httpx
import jwt

ROOT = Path(__file__).resolve().parent.parent
SCHEMA = ROOT / "docs" / "openapi.json"
PASSWORD = "Correct-Horse-Battery-9"  # noqa: S105  # only for accounts that this script makes
# Everything else has to refuse a request without a token. Agents and the payment provider bring
# proof of their own, which other tests cover.
PUBLIC = {
    "/api/v1/auth/register",
    "/api/v1/auth/resend-verification",
    "/api/v1/auth/verify-email",
    "/api/v1/auth/login",
    "/api/v1/auth/refresh",
    "/api/v1/auth/forgot-password",
    "/api/v1/auth/reset-password",
    "/api/v1/billing/plans",
    "/api/v1/billing/webhooks/{provider}",
    "/api/v1/invitations/accept",
    "/api/v1/invitations/preview",
    # A link for a computer is the proof here.
    "/api/v1/devices/enroll/preview",
    "/api/v1/devices/enroll",
    # Not reachable from outside, which is checked separately.
    "/health/live",
    "/health/ready",
}
COMPUTER = {"os_version": "Windows 11", "agent_version": "1.0.0"}
COMMAND_OF_STAFF = "docker compose run --rm --no-deps migrate python -m app.admin.cli".split()
failures: list[str] = []


def check(name: str, passed: bool, seen: object = "") -> None:
    print(f"{'ok  ' if passed else 'FAIL'} {name}" + ("" if passed else f": {seen}"))
    if not passed:
        failures.append(name)


class Account:
    def __init__(self, web: httpx.Client, mail: str, name: str) -> None:
        self.email = f"{name}-{uuid.uuid4().hex[:10]}@example.com"
        given = {
            "full_name": "Security Check",
            "email": self.email,
            "password": PASSWORD,
            "organization_name": f"Security {name}",
        }
        web.post("/api/v1/auth/register", json=given).raise_for_status()
        token = _emailed_token(mail, self.email)
        web.post("/api/v1/auth/verify-email", json={"token": token}).raise_for_status()
        answer = web.post(
            "/api/v1/auth/login", json={"email": self.email, "password": PASSWORD}
        ).raise_for_status()
        self.cookie = answer.headers["set-cookie"]
        self.token = answer.json()["access_token"]
        me = web.get("/api/v1/auth/me", headers=self.bearer()).raise_for_status().json()
        self.org = me["memberships"][0]["organization_id"]

    def bearer(self, token: str | None = None) -> dict[str, str]:
        return {"Authorization": f"Bearer {token or self.token}"}

    def headers(self, org: str | None = None) -> dict[str, str]:
        return {**self.bearer(), "X-Organization-ID": org or self.org}


def _emailed_token(mail: str, address: str) -> str:
    for _ in range(60):
        found = httpx.get(f"{mail}/api/v1/search", params={"query": f"to:{address}"}).json()
        if found["messages"]:
            body = httpx.get(f"{mail}/api/v1/message/{found['messages'][0]['ID']}").json()["Text"]
            return re.search(r"#token=(\S+)", body)[1]  # type: ignore[index]
        time.sleep(0.5)
    raise SystemExit("The verification email did not arrive.")


def operations() -> list[tuple[str, str]]:
    paths = json.loads(SCHEMA.read_text())["paths"]
    return [(method.upper(), path) for path, item in paths.items() for method in item]


def filled(path: str) -> str:
    return re.sub(r"\{[^}]+\}", str(uuid.uuid4()), path)


def private_parts(web: httpx.Client) -> None:
    for path in ("/health/ready", "/metrics", "/docs", "/openapi.json", "/.env", "/.git/config"):
        answer = web.get(path)
        secret = answer.status_code == 200
        check(f"{path} is not public", not secret, answer.status_code)
    for path in ("/api/v1/docs", "/api/v1/openapi.json", "/api/../metrics", "/api/%2e%2e/metrics"):
        answer = web.get(path)
        check(f"{path} is not public", answer.status_code == 404, answer.status_code)
    bucket = web.get("/workpulse-private/")
    check("the storage lists nothing without a signature", bucket.status_code in (403, 404), bucket)


def headers_of_answers(web: httpx.Client) -> None:
    page = web.get("/login")
    policy = page.headers.get("content-security-policy", "")
    scripts = policy.partition("script-src")[2].partition(";")[0]
    own = "nonce-" in scripts and "unsafe" not in scripts
    check("pages allow only their own scripts", own, policy)
    check("other pages cannot put them in a frame", "frame-ancestors 'none'" in policy, policy)
    check("pages forbid guessing the type", page.headers.get("x-content-type-options") == "nosniff")
    api = web.get("/api/v1/auth/me")
    check("answers of the API are not kept", api.headers.get("cache-control") == "no-store")
    names = {"x-powered-by"} & (set(page.headers) | set(api.headers))
    versions = [v for h in (page, api) if re.search(r"\d", v := h.headers.get("server", ""))]
    check("answers do not name versions of programs", not names and not versions, (names, versions))
    foreign = {"Origin": "https://evil.example", "Access-Control-Request-Method": "GET"}
    for answer in (
        web.options("/api/v1/auth/me", headers=foreign),
        web.get("/api/v1/billing/plans", headers=foreign),
    ):
        allowed = answer.headers.get("access-control-allow-origin")
        check(f"another origin cannot read ({answer.request.method})", allowed is None, allowed)


def tokens(web: httpx.Client, account: Account) -> None:
    claims = jwt.decode(account.token, options={"verify_signature": False})
    head, body, signature = account.token.split(".")
    none = base64.urlsafe_b64encode(b'{"alg":"none","typ":"JWT"}').rstrip(b"=").decode()
    other = jwt.encode({**claims, "sub": str(uuid.uuid4())}, "x" * 40, algorithm="HS256")
    forged = {
        "without a signature": f"{none}.{body}.",
        "with a signature of another content": f"{other.rpartition('.')[0]}.{signature}",
        "with another key": jwt.encode(claims, "change-me-" * 4, algorithm="HS256"),
        "that is only text": "null",
        "without an end": f"{head}.{body}",
    }
    for name, token in forged.items():
        answer = web.get("/api/v1/auth/me", headers=account.bearer(token))
        check(f"a token {name} is refused", answer.status_code == 401, answer.status_code)
    flags = account.cookie.lower()
    check("scripts cannot read the session cookie", "httponly" in flags, flags)
    check("other sites cannot send the session cookie", "samesite=strict" in flags, flags)
    open_ones = []
    for method, path in operations():
        if path in PUBLIC:
            continue
        answer = web.request(method, filled(path), headers={"X-Organization-ID": account.org})
        if answer.status_code != 401:
            open_ones.append((method, path, answer.status_code))
    check("every other operation needs a token", not open_ones, open_ones)


def other_tenants(web: httpx.Client, mine: Account, other: Account) -> None:
    """As the owner of one organization, ask for another one."""
    reached = []
    for method, path in operations():
        if path in PUBLIC or "{device_id}" in path or path.startswith("/api/v1/auth/"):
            continue
        url = path.replace("{organization_id}", other.org).replace("{id}", other.org)
        answer = web.request(method, filled(url), headers=mine.headers(other.org), json={})
        # The list of a person's own organizations is the one answer that ignores the header.
        own_list = path == "/api/v1/organizations" and other.org not in answer.text
        if answer.status_code < 400 and not own_list:
            reached.append((method, path, answer.status_code))
    check("an owner reaches nothing in another organization", not reached, reached)


def large_requests(web: httpx.Client) -> None:
    answer = web.post("/api/v1/auth/login", content=b"x" * 3_000_000)
    check("a huge request is refused", answer.status_code == 413, answer.status_code)
    deep = b"[" * 200_000
    answer = web.post(
        "/api/v1/auth/login", content=deep, headers={"Content-Type": "application/json"}
    )
    check("deeply nested JSON breaks nothing", answer.status_code in (400, 422), answer.status_code)


class Fuzzer:
    """Thousands of wrong and unusual requests. None may cause an error in the server."""

    def __init__(
        self,
        name: str,
        url: str,
        headers: dict[str, str],
        seconds: int,
        *only: str,
        schema: dict[str, Any] | None = None,
    ) -> None:
        self.name = name
        self.folder = tempfile.TemporaryDirectory()
        described = Path(self.folder.name) / "openapi.json"
        described.write_text(json.dumps(schema) if schema else SCHEMA.read_text())
        command = [
            "schemathesis", "run", str(described), "--url", url, *only,
            "--checks", "not_a_server_error", "--phases", "coverage,fuzzing",
            "--max-time", str(seconds), "--workers", "2", "--continue-on-failure",
            "--warnings", "off", "--no-color",
        ]  # fmt: skip
        for key, value in headers.items():
            command += ["-H", f"{key}:{value}"]
        self.process = subprocess.Popen(  # noqa: S603
            command, cwd=self.folder.name, stdout=subprocess.PIPE, text=True
        )

    def finish(self) -> None:
        output = self.process.communicate()[0]
        count = re.search(r"(\d+) generated", output)
        requests = int(count[1]) if count else 0
        passed = self.process.returncode == 0 and requests > 100
        if not passed:
            print("\n".join(output.splitlines()[-60:]))
        check(f"{requests} unusual requests of {self.name} cause no server error", passed, "above")
        self.folder.cleanup()


def linked_computer(web: httpx.Client, owner: Account) -> tuple[str, str]:
    """The ID and credential of a computer, as the agent gets them."""
    person = {"full_name": "Ravi Kumar", "work_email": f"{uuid.uuid4().hex[:8]}@example.com"}
    employee = web.post("/api/v1/employees", json=person, headers=owner.headers())
    link = web.post(
        "/api/v1/devices/enrollments",
        json={"employee_id": employee.raise_for_status().json()["id"]},
        headers=owner.headers(),
    )
    token = re.split(r"[#=]", link.raise_for_status().json()["link"])[-1]
    preview = web.post("/api/v1/devices/enroll/preview", json={"token": token})
    computer = {
        "token": token,
        "accepted_notice_version": preview.raise_for_status().json()["notice_version"],
        "name": "DESK-1",
        **COMPUTER,
    }
    linked = web.post("/api/v1/devices/enroll", json=computer).raise_for_status()
    return linked.json()["device_id"], linked.json()["credential"]


def schema_for(device_id: str) -> dict[str, Any]:
    """What a computer can call, with its own ID in place, because any other one ends early."""
    schema: dict[str, Any] = json.loads(SCHEMA.read_text())
    paths = {}
    for path, item in schema["paths"].items():
        # A new credential would end the one that the test uses.
        if "{device_id}" in path and not path.endswith("/credentials"):
            for operation in item.values():
                operation["parameters"] = [
                    p for p in operation["parameters"] if p["name"] != "device_id"
                ]
            paths[path.replace("{device_id}", device_id)] = item
    return {**schema, "paths": paths}


def code_of_app(secret: str) -> str:
    moment = struct.pack(">Q", int(time.time()) // 30)
    digest = hmac.new(base64.b32decode(secret), moment, "sha1").digest()
    offset = digest[-1] & 15
    number = struct.unpack(">I", digest[offset : offset + 4])[0] & 0x7FFFFFFF
    return str(number % 1_000_000).zfill(6)


def become_staff(web: httpx.Client, account: Account) -> None:
    area = "/api/v1/admin/overview"
    before = web.get(area, headers=account.bearer()).status_code
    check("the platform area does not exist for a customer", before == 404, before)
    subprocess.run(  # noqa: S603
        [*COMMAND_OF_STAFF, "add", account.email], cwd=ROOT, check=True, capture_output=True
    )
    without = web.get(area, headers=account.bearer()).status_code
    check("a password alone does not open the platform area", without == 403, without)
    factor = "/api/v1/auth/second-factor"
    setup = web.post(f"{factor}/setup", json={"password": PASSWORD}, headers=account.bearer())
    code = {"code": code_of_app(setup.raise_for_status().json()["secret"])}
    web.post(f"{factor}/confirm", json=code, headers=account.bearer()).raise_for_status()
    after = web.get(area, headers=account.bearer()).status_code
    check("with the second step it opens", after == 200, after)


def fuzz(
    web: httpx.Client, url: str, owner: Account, staff: Account, seconds: int, *, throwaway: bool
) -> None:
    # These would end the session or the credential that the test uses, or need other proof.
    others = r"/auth/|/enroll|/webhooks/|/admin/|device_id|/health/"
    device_id, credential = linked_computer(web, owner)
    area = ["--include-path-regex", "/admin/"]
    if not throwaway:
        area += ["--include-method", "GET"]
    for running in [
        Fuzzer("a customer", url, owner.headers(), seconds, "--exclude-path-regex", others),
        Fuzzer("the staff", url, staff.bearer(), seconds, *area),
        Fuzzer(
            "a computer",
            url,
            {"Authorization": f"Bearer {credential}"},
            seconds,
            schema=schema_for(device_id),
        ),
    ]:
        running.finish()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://localhost:8080")
    parser.add_argument("--mail", default="http://localhost:8025", help="address of Mailpit")
    parser.add_argument("--fuzz-seconds", type=int, default=60)
    parser.add_argument(
        "--throwaway", action="store_true", help="also try to change plans and organizations"
    )
    given = parser.parse_args()
    if urlsplit(given.url).hostname not in ("localhost", "127.0.0.1"):
        parser.error("This script only attacks a system on this computer.")
    with httpx.Client(base_url=given.url, timeout=30) as web:
        private_parts(web)
        headers_of_answers(web)
        mine, other = Account(web, given.mail, "mine"), Account(web, given.mail, "other")
        tokens(web, mine)
        other_tenants(web, mine, other)
        large_requests(web)
        become_staff(web, other)
        fuzz(web, given.url, mine, other, given.fuzz_seconds, throwaway=given.throwaway)
    print(f"\n{len(failures)} checks failed." if failures else "\nAll checks passed.")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
