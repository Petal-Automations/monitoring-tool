"""Install the Helm chart in an empty test cluster, use it, upgrade it, roll it back, and restore it.

It needs docker, kubectl, helm, openssl, a k3s cluster on this computer whose address is in
KUBECONFIG, and the images workpulse/backend and workpulse/web with the tags check-1 and check-2 in
that cluster. .github/workflows/ci.yml shows how to make all of it. Then:

uv run --no-project --with httpx --with pyjwt --with pyrage python scripts/cluster_check.py

It creates the namespaces workpulse and parts, and refuses to run if one exists already.
"""

import base64
import json
import os
import re
import secrets
import socket
import ssl
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlsplit

import httpx
import pyrage
from backup_check import CONTENT, PROTECTION, ask_for_report, comparable
from failure_check import Computer, eventually
from security_check import PASSWORD, ROOT, Account, check, failures, linked_computer

APP, FILES = "app.workpulse.test", "files.workpulse.test"
MAIL = "mailpit.parts.svc.cluster.local"
PORT = int(os.environ.get("CLUSTER_HTTPS_PORT", "443"))
CHART = "infrastructure/helm/workpulse"
IN = ("-n", "workpulse")


def run(*command: str, text: str | None = None, allow: bool = False) -> str:
    done = subprocess.run(  # noqa: S603
        command, cwd=ROOT, input=text, capture_output=True, text=True
    )
    if done.returncode and not allow:
        raise SystemExit(f"{' '.join(command)}: {done.stderr or done.stdout}")
    return done.stdout + (done.stderr if allow else "")


def kubectl(*args: str, text: str | None = None, allow: bool = False) -> str:
    return run("kubectl", *args, text=text, allow=allow)


def apply(*objects: dict[str, object]) -> None:
    kubectl("apply", "-f", "-", text=json.dumps({"apiVersion": "v1", "kind": "List", "items": objects}))


def made(kind: str, namespace: str, name: str, data: dict[str, str]) -> dict[str, object]:
    key = "stringData" if kind == "Secret" else "data"
    return {"apiVersion": "v1", "kind": kind, "metadata": {"name": name, "namespace": namespace}, key: data}


def names_lead_here() -> None:
    """The two names of the test exist only in this program."""
    real = socket.getaddrinfo

    def getaddrinfo(host: object, port: object, *args: object, **more: object) -> object:
        if host in (APP, FILES):
            host, port = "127.0.0.1", PORT
        return real(host, port, *args, **more)  # type: ignore[arg-type]

    socket.getaddrinfo = getaddrinfo  # type: ignore[assignment]


def certificates(folder: Path) -> dict[str, dict[str, str]]:
    ca = [str(folder / "ca.key"), str(folder / "ca.crt")]
    run("openssl", "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:P-256", "-nodes",
        "-days", "2", "-subj", "/CN=WorkPulse test", "-keyout", ca[0], "-out", ca[1],
        "-addext", "keyUsage=critical,keyCertSign")  # fmt: skip
    found = {}
    for name in (APP, FILES, MAIL):
        key, certificate = folder / f"{name}.key", folder / f"{name}.crt"
        run("openssl", "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:P-256", "-nodes",
            "-days", "2", "-subj", f"/CN={name[:60]}", "-addext", f"subjectAltName=DNS:{name}",
            "-addext", "basicConstraints=critical,CA:FALSE", "-CA", ca[1], "-CAkey", ca[0],
            "-keyout", str(key), "-out", str(certificate))  # fmt: skip
        found[name] = {"tls.crt": certificate.read_text(), "tls.key": key.read_text()}
    return found


def prepare(folder: Path, recipient: str) -> None:
    tls = certificates(folder)
    owner, app = secrets.token_hex(16), secrets.token_hex(16)
    s3 = {"key": secrets.token_hex(10), "secret": secrets.token_hex(20)}
    database = "postgresql+psycopg://{}:{}@postgres.parts.svc.cluster.local:5432/workpulse"
    # Nothing may run here with more rights than the strictest rules of Kubernetes allow.
    strict = {"pod-security.kubernetes.io/enforce": "restricted"}
    apply(
        {"apiVersion": "v1", "kind": "Namespace", "metadata": {"name": "parts"}},
        {"apiVersion": "v1", "kind": "Namespace", "metadata": {"name": "workpulse", "labels": strict}},
        made("ConfigMap", "parts", "roles",
             {"init-roles.sh": (ROOT / "infrastructure/postgres/init-roles.sh").read_text()}),
        made("Secret", "parts", "postgres",
             {"POSTGRES_DB": "workpulse", "POSTGRES_PASSWORD": secrets.token_hex(16),
              "WP_OWNER_PASSWORD": owner, "WP_APP_PASSWORD": app}),
        made("Secret", "parts", "objectstore",
             {"AWS_ACCESS_KEY_ID": s3["key"], "AWS_SECRET_ACCESS_KEY": s3["secret"]}),
        made("Secret", "parts", "files-tls", tls[FILES]),
        made("Secret", "parts", "mailpit-tls", tls[MAIL]),
        made("Secret", "workpulse", "workpulse-tls", tls[APP]),
        made("ConfigMap", "workpulse", "ca", {"ca.crt": (folder / "ca.crt").read_text()}),
        made("Secret", "workpulse", "workpulse", {
            "WP_DATABASE_URL": database.format("workpulse_app", app),
            "WP_REDIS_URL": "redis://redis.parts.svc.cluster.local:6379/0",
            "WP_JWT_SECRET": secrets.token_hex(32),
            "WP_ENCRYPTION_KEY": secrets.token_hex(32),
            "WP_S3_ACCESS_KEY": s3["key"],
            "WP_S3_SECRET_KEY": s3["secret"],
        }),
        made("Secret", "workpulse", "workpulse-migration",
             {"WP_MIGRATION_DATABASE_URL": database.format("workpulse_owner", owner)}),
        made("Secret", "workpulse", "workpulse-backup", {
            "WP_BACKUP_ACCESS_KEY": s3["key"],
            "WP_BACKUP_SECRET_KEY": s3["secret"],
            "WP_BACKUP_RECIPIENT": recipient,
        }),
    )  # fmt: skip
    kubectl("apply", "-f", "infrastructure/test-cluster/parts.yaml")
    kubectl("-n", "parts", "wait", "--for=condition=Available", "deployment", "--all", "--timeout=180s")


def install(tag: str, *more: str, minutes: int = 6, allow: bool = False) -> str:
    """The same script as for production."""
    values = "infrastructure/test-cluster/values.yaml"
    return run(
        "env", f"DEPLOY_TIMEOUT={minutes}m", "scripts/deploy.sh", "workpulse", tag, values, *more, allow=allow
    )


@contextmanager
def forwarded(service: str, port: int) -> Iterator[str]:
    program = subprocess.Popen(  # noqa: S603
        ["kubectl", "-n", "parts", "port-forward", f"service/{service}", f":{port}"],
        stdout=subprocess.PIPE, text=True,
    )  # fmt: skip
    try:
        assert program.stdout
        line = program.stdout.readline()
        yield f"http://127.0.0.1:{re.search(r':(\d+) ->', line)[1]}"  # type: ignore[index]
    finally:
        program.terminate()
        program.wait()


def psql(sql: str, database: str = "workpulse") -> list[str]:
    ask = ("exec", "-i", "deployment/postgres", "--", "psql", "-U", "postgres", "-qAt")
    return kubectl("-n", "parts", *ask, "-v", "ON_ERROR_STOP=1", "-d", database, text=sql).splitlines()


class Visitor(threading.Thread):
    """Opens a page and asks the API all the time, and remembers what went wrong."""

    def __init__(self) -> None:
        super().__init__(daemon=True)
        self.wrong: list[str] = []
        self.count = 0
        self.done = threading.Event()

    def run(self) -> None:
        with httpx.Client(base_url=f"https://{APP}", timeout=15, verify=CONTEXT) as web:
            while not self.done.is_set():
                for path in ("/login", "/api/v1/billing/plans"):
                    try:
                        answer = web.get(path)
                        problem = "" if answer.status_code < 500 else str(answer.status_code)
                    except httpx.HTTPError as error:
                        problem = type(error).__name__
                    self.count += 1
                    if problem:
                        self.wrong.append(f"{path}: {problem}")
                time.sleep(0.1)

    def result(self, name: str) -> None:
        self.done.set()
        self.join(20)
        check(f"{name}: {self.count} requests were answered", not self.wrong, self.wrong[:5])


def from_pod(where: str, address: str) -> bool:
    """Whether a program of WorkPulse can open a connection."""
    host, _, port = address.rpartition(":")
    ask = f"import socket; socket.create_connection(({host!r}, {port}), 4); print('open')"
    said = kubectl(*IN, "exec", f"deployment/{where}", "--", "python", "-c", ask, allow=True)
    return said.strip() == "open"


def network(web: httpx.Client) -> None:
    check("a worker reaches the database",
          from_pod("workpulse-worker-default", "postgres.parts.svc.cluster.local:5432"))  # fmt: skip
    for name, address in {
        "the keys of the cloud account": "169.254.169.254:80",
        "a port that nobody allowed": "mailpit.parts.svc.cluster.local:8025",
        "Kubernetes itself": "kubernetes.default.svc.cluster.local:443",
    }.items():
        check(f"a worker does not reach {name}", not from_pod("workpulse-worker-default", address))
    other = ("-n", "parts", "exec", "deployment/mailpit", "--", "wget", "-qO-", "-T", "4")
    itself = kubectl(*other, "http://127.0.0.1:8025/api/v1/info", allow=True)
    said = kubectl(*other, "http://workpulse-api.workpulse/metrics", allow=True)
    check(
        "another namespace does not reach the API",
        "Version" in itself and "can't connect" in said,
        (itself, said),
    )
    for path in ("/metrics", "/health/ready"):
        check(f"{path} is not public", web.get(path).status_code == 404)


def report(web: httpx.Client, owner: Account) -> None:
    """The report worker makes a file, and a browser gets it from the storage."""
    made_report = ask_for_report(web, owner)
    signed = web.post(f"/api/v1/reports/{made_report}/download", headers=owner.headers())
    url = signed.raise_for_status().json()["url"]
    check("files come from the storage over HTTPS", urlsplit(url).netloc == FILES, url[:60])
    check("the file of a report opens", web.get(url).status_code == 200)
    check("it does not open without the signature", web.get(url.partition("?")[0]).status_code == 403)


def backup(folder: Path, identity: str) -> None:
    kubectl(*IN, "create", "job", "backup-now", "--from=cronjob/workpulse-backup")
    kubectl(*IN, "wait", "--for=condition=Complete", "job/backup-now", "--timeout=240s")
    content, protection = psql(CONTENT), psql(PROTECTION)
    key = kubectl(*IN, "logs", "job/backup-now", "-c", "store").split()[0]
    folder.chmod(0o777)
    env = json.loads(kubectl(*IN, "get", "secret", "workpulse-backup", "-o", "json"))["data"]
    with forwarded("objectstore", 8333) as storage:
        subprocess.run(  # noqa: S603
            ["docker", "run", "--rm", "--network=host", "-v", f"{folder}:/work", *(
                part for pair in {
                    "WP_BACKUP_ENDPOINT_URL": storage,
                    "WP_BACKUP_BUCKET": "workpulse-backups",
                    "WP_BACKUP_IDENTITY": identity,
                    "WP_BACKUP_ACCESS_KEY": _plain(env["WP_BACKUP_ACCESS_KEY"]),
                    "WP_BACKUP_SECRET_KEY": _plain(env["WP_BACKUP_SECRET_KEY"]),
                    "NO_PROXY": "127.0.0.1",
                }.items() for part in ("-e", "=".join(pair))
            ), "workpulse/backend:check-1", "python", "-m", "app.worker.backup", "fetch", key, "/work/database.dump"],
            check=True, stdout=subprocess.DEVNULL,
        )  # fmt: skip
    psql("CREATE DATABASE restored OWNER workpulse_owner")
    with (folder / "database.dump").open("rb") as dump:
        subprocess.run(
            ["kubectl", "-n", "parts", "exec", "-i", "deployment/postgres", "--", "pg_restore", "-U", "postgres",
             "-d", "restored", "--single-transaction", "--exit-on-error"], stdin=dump, check=True,
        )  # fmt: skip
    # Some programs went on writing after the dump, so only tables that stand still are compared.
    moving = {line.split("|")[0] for line in set(content) ^ set(psql(CONTENT))}
    restored = psql(CONTENT, "restored")
    different = {line.split("|")[0] for line in set(content) ^ set(restored)} - moving - {"job_runs"}
    check(f"{len(restored)} tables came back from the encrypted backup", not different, different)
    rules = [{comparable(rule) for rule in side} for side in (protection, psql(PROTECTION, "restored"))]
    check(
        f"{len(rules[0])} rules and rights came back", rules[0] == rules[1], sorted(rules[0] ^ rules[1])[:4]
    )


def _plain(value: str) -> str:
    return base64.b64decode(value).decode()


def versions() -> set[str]:
    path = "{range .items[*]}{.spec.template.spec.containers[0].image}{'\\n'}{end}".replace("'", '"')
    images = kubectl(*IN, "get", "deployments", "-o", f"jsonpath={path}").split()
    return {image.rpartition(":")[2] for image in images}


def change(web: httpx.Client, owner: Account) -> None:
    """A new version, a broken one, and the way back, while people and a computer go on."""
    policy = web.get("/api/v1/policies", headers=owner.headers()).raise_for_status().json()[0]
    allowed = {"record_activity": True, "only_scheduled_hours": False}
    web.patch(f"/api/v1/policies/{policy['id']}", json=allowed, headers=owner.headers()).raise_for_status()
    computer = Computer(f"https://{APP}", *linked_computer(web, owner))
    computer.web = httpx.Client(
        base_url=f"https://{APP}", timeout=15, verify=CONTEXT, headers=computer.web.headers
    )
    computer.start()

    visitor = Visitor()
    visitor.start()
    install("check-2")
    check("the new version runs", versions() == {"check-2"}, versions())
    visitor.result("during the upgrade")

    visitor = Visitor()
    visitor.start()
    # The migration refuses to start with it, and so nothing else is touched.
    said = install("check-1", "--set", "settings.WP_PUBLIC_WEB_URL=http://unsafe.example", allow=True)
    check("a version that cannot start is refused", "failed" in said.lower(), said[-300:])
    check("the version before it goes on", versions() == {"check-2"}, versions())
    # The programs of this one never start, so the script goes back by itself.
    said = install("missing", minutes=1, allow=True)
    check("the script goes back from a version that does not start", "is running again" in said, said[-300:])
    check("the version before it runs again", versions() == {"check-2"}, versions())
    visitor.result("during two failed upgrades")

    visitor = Visitor()
    visitor.start()
    run("helm", "rollback", "workpulse", "1", *IN, "--wait", "--timeout", "6m")
    check("the first version is back", versions() == {"check-1"}, versions())
    visitor.result("during the way back")

    check("the computer goes on", computer.goes_on(), computer.refused)
    computer.done.set()
    computer.join(30)
    rows = psql(f"SELECT id FROM activity_spans WHERE organization_id = '{owner.org}'")
    check(f"all {len(rows)} records of the computer are there once",
          sorted(rows) == sorted(set(computer.confirmed)))  # fmt: skip
    print(f"     the computer had to repeat: {computer.refused}")


def main() -> int:
    global CONTEXT
    server = kubectl("config", "view", "--minify", "-o", "jsonpath={.clusters[0].cluster.server}")
    if urlsplit(server).hostname not in ("127.0.0.1", "localhost"):
        raise SystemExit(f"{server} is not a test cluster on this computer.")
    names = kubectl("get", "namespaces", "-o", "name").split()
    if {"namespace/workpulse", "namespace/parts"} & set(names):
        raise SystemExit("The namespace workpulse or parts exists already. Look at it first.")
    names_lead_here()
    # None of this may leave the computer through a proxy.
    os.environ["NO_PROXY"] = os.environ["no_proxy"] = f"127.0.0.1,localhost,{APP},{FILES}"
    identity = pyrage.x25519.Identity.generate()
    with tempfile.TemporaryDirectory() as name:
        folder = Path(name)
        prepare(folder, str(identity.to_public()))
        CONTEXT = ssl.create_default_context(cafile=str(folder / "ca.crt"))
        for bucket in ("workpulse-private", "workpulse-backups"):
            ask = f'echo "s3.bucket.create -name {bucket}" | weed shell'
            kubectl("-n", "parts", "exec", "deployment/objectstore", "--", "sh", "-c", ask)
        began = time.monotonic()
        install("check-1")
        print(f"     {time.monotonic() - began:.0f} s to install it")
        with (
            forwarded("mailpit", 8025) as mail,
            httpx.Client(base_url=f"https://{APP}", timeout=20, verify=CONTEXT) as web,
        ):
            check("the page opens over HTTPS", eventually(lambda: web.get("/login").status_code == 200))
            owner = Account(web, mail, "cluster")
            check("a person registers, gets an email over STARTTLS, and signs in", bool(owner.org))
            network(web)
            report(web, owner)
            backup(folder, str(identity))
            change(web, owner)
            login = {"email": owner.email, "password": PASSWORD}
            check("people can sign in", web.post("/api/v1/auth/login", json=login).is_success)
    restarts = kubectl(
        *IN, "get", "pods", "-o", "jsonpath={.items[*].status.containerStatuses[*].restartCount}"
    )
    check("no program had to be restarted", not set(restarts.split()) - {"0"}, restarts)
    print(f"\n{len(failures)} checks failed." if failures else "\nAll checks passed.")
    return 1 if failures else 0


CONTEXT: ssl.SSLContext


if __name__ == "__main__":
    sys.exit(main())
