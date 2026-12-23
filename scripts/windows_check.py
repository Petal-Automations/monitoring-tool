"""Use the installed Windows agent as an employee does, with the real server on the same computer.

It downloads the setup file for one employee, as an administrator does, and clicks through the
windows of the real programs: install, read the notice, link the computer, work, take a break and
quit. Then it asks the server what has arrived. Run it only on a disposable Windows
computer with PostgreSQL (PGBIN), because it installs the agent and removes it again:

    uv run --project backend --with pywinauto --with "fakeredis[lua]" \
        python scripts/windows_check.py desktop-agent/artifacts/installer/WorkPulseAgent-0.8.0.exe
"""

import asyncio
import contextlib
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
import uuid
import zipfile
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
PORT, DATABASE, REDIS, STORAGE = 8010, 55440, 56390, 8333
SERVER = f"http://127.0.0.1:{PORT}"
PASSWORD = "Correct-Horse-Battery-9"  # noqa: S105  # only for this throwaway system
PROGRAM = Path(os.environ.get("PROGRAMFILES", "")) / "WorkPulse" / "WorkPulseAgent.exe"
STORE = "https://github.com/seaweedfs/seaweedfs/releases/latest/download/windows_amd64.zip"

SETTINGS = {
    "WP_ENVIRONMENT": "test",
    "WP_DATABASE_URL": f"postgresql+psycopg://workpulse_app:app@127.0.0.1:{DATABASE}/workpulse",
    "WP_MIGRATION_DATABASE_URL": (
        f"postgresql+psycopg://workpulse_owner:owner@127.0.0.1:{DATABASE}/workpulse"
    ),
    "WP_REDIS_URL": f"redis://127.0.0.1:{REDIS}/0",
    "WP_PUBLIC_WEB_URL": SERVER,
    "WP_JWT_SECRET": "only-for-this-throwaway-system-0000",
    "WP_S3_ENDPOINT_URL": f"http://127.0.0.1:{STORAGE}",
    "WP_S3_ACCESS_KEY": "test-access",
    "WP_S3_SECRET_KEY": "test-secret-test-secret",
}


def check(true: Any, what: str) -> None:
    if not true:
        raise SystemExit(f"FAILED: {what}")
    print(f"ok: {what}", flush=True)


def eventually(what: str, find: Callable[[], Any], seconds: float = 60) -> Any:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if found := find():
            check(True, what)
            return found
        time.sleep(1)
    check(False, what)


# The server: a new PostgreSQL, a stand-in for Redis, a real object storage and the real API


def serve() -> None:
    """In a process of its own. psycopg does not work with the usual event loop of Windows."""
    import uvicorn
    from fakeredis import TcpFakeServer

    redis = TcpFakeServer(("127.0.0.1", REDIS), server_type="redis")
    threading.Thread(target=redis.serve_forever, daemon=True).start()
    server = uvicorn.Server(uvicorn.Config("app.main:app", host="127.0.0.1", port=PORT))
    asyncio.run(server.serve(), loop_factory=asyncio.SelectorEventLoop)


def start_server(setup: Path, folder: Path, processes: list[subprocess.Popen[bytes]]) -> None:
    binaries = Path(os.environ["PGBIN"])
    data = folder / "database"
    env = {
        **os.environ,
        **SETTINGS,
        "WP_AGENT_INSTALLER": str(setup),
        "PATH": f"{binaries}{os.pathsep}{os.environ['PATH']}",
        "PGHOST": "127.0.0.1",
        "PGPORT": str(DATABASE),
        "POSTGRES_USER": "admin",
        "POSTGRES_DB": "workpulse",
        "WP_OWNER_PASSWORD": "owner",
        "WP_APP_PASSWORD": "app",
        "AWS_ACCESS_KEY_ID": SETTINGS["WP_S3_ACCESS_KEY"],
        "AWS_SECRET_ACCESS_KEY": SETTINGS["WP_S3_SECRET_KEY"],
    }
    for name in ("PGPASSWORD", "PGUSER", "PGDATA"):
        env.pop(name, None)

    def run(*command: str | Path, cwd: Path = ROOT) -> None:
        subprocess.run([str(part) for part in command], cwd=cwd, env=env, check=True)

    def start(*command: str | Path) -> None:
        log = (folder / f"{Path(command[0]).stem}-{len(processes)}.log").open("wb")
        processes.append(
            subprocess.Popen(
                [str(part) for part in command],
                cwd=ROOT / "backend",
                env=env,
                stdout=log,
                stderr=subprocess.STDOUT,
            )
        )

    tool = ".exe" if os.name == "nt" else ""
    run(binaries / f"initdb{tool}", "-D", data, "-U", "admin", "-A", "trust", "-E", "UTF8")
    # pg_ctl also works for an administrator, which GitHub's user is.
    log = folder / "postgres.log"
    options = f"-p {DATABASE} -c listen_addresses=127.0.0.1"
    if os.name != "nt":
        options += f" -k {folder}"
    run(binaries / f"pg_ctl{tool}", "-D", data, "-l", log, "-o", options, "-w", "start")
    run(binaries / f"createdb{tool}", "-U", "admin", "workpulse")
    shell = r"C:\Program Files\Git\bin\bash.exe" if os.name == "nt" else "sh"
    run(shell, "infrastructure/postgres/init-roles.sh")

    archive = folder / "storage.zip"
    urllib.request.urlretrieve(STORE, archive)  # noqa: S310  # a fixed https address
    with zipfile.ZipFile(archive) as files:
        files.extractall(folder / "storage")
    (folder / "objects").mkdir()
    start(
        folder / "storage" / "weed.exe",
        "server",
        "-s3",
        f"-s3.port={STORAGE}",
        f"-dir={folder / 'objects'}",
        "-ip=127.0.0.1",
        "-ip.bind=127.0.0.1",
    )
    run(sys.executable, "-m", "alembic", "upgrade", "head", cwd=ROOT / "backend")
    start(sys.executable, Path(__file__).resolve(), "--serve")


class Api:
    """The owner of an organization, through the public API."""

    def __init__(self) -> None:
        self.headers = {"Content-Type": "application/json", "Origin": SERVER}

    def call(self, method: str, path: str, body: Any = None) -> Any:
        request = urllib.request.Request(  # noqa: S310  # this computer
            f"{SERVER}/api/v1{path}",
            method=method,
            headers=self.headers,
            data=None if body is None else json.dumps(body).encode(),
        )
        with urllib.request.urlopen(request, timeout=20) as answer:  # noqa: S310
            content = answer.read()
        return json.loads(content) if content else None


def ready(path: str = "/health/ready") -> bool:
    with contextlib.suppress(OSError), urllib.request.urlopen(SERVER + path, timeout=5) as answer:  # noqa: S310
        return bool(answer.status == 200)
    return False


def verify_email(address: str) -> None:
    """The only shortcut. No mail server runs here, and other tests cover the email."""
    from sqlalchemy import create_engine, text

    engine = create_engine(SETTINGS["WP_MIGRATION_DATABASE_URL"])
    with engine.begin() as db:
        db.execute(
            text("UPDATE users SET email_verified_at = now() WHERE email = :email"),
            {"email": address},
        )
    engine.dispose()


def make_organization() -> tuple[Api, str]:
    owner, address = Api(), "owner@example.com"
    owner.call(
        "POST",
        "/auth/register",
        {
            "full_name": "Asha Rao",
            "email": address,
            "password": PASSWORD,
            "organization_name": "Lotus Support",
        },
    )
    verify_email(address)
    token = owner.call("POST", "/auth/login", {"email": address, "password": PASSWORD})
    owner.headers["Authorization"] = f"Bearer {token['access_token']}"
    owner.headers["X-Organization-ID"] = owner.call("GET", "/auth/me")["memberships"][0][
        "organization_id"
    ]
    policy = next(p for p in owner.call("GET", "/policies") if p["is_default"])
    owner.call(
        "PATCH",
        f"/policies/{policy['id']}",
        {
            "record_activity": True,
            "record_applications": True,
            "record_websites": True,
            "take_screenshots": True,
            "screenshot_seconds": 60,
            "only_scheduled_hours": False,
        },
    )
    employee = owner.call(
        "POST", "/employees", {"full_name": "Ravi Kumar", "work_email": "ravi@example.com"}
    )
    return owner, employee["id"]


# The employee


def run_silently(setup: Path) -> None:
    done = subprocess.run([setup, "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART"], timeout=180)
    check(done.returncode == 0, f"{setup.name} works")


def download(owner: Api, link: str, to: Path) -> None:
    request = urllib.request.Request(  # noqa: S310  # a fixed address on this computer
        f"{SERVER}/api/v1/devices/setup-file",
        json.dumps({"token": link.split("#token=")[1]}).encode(),
        {**owner.headers, "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=60) as answer:  # noqa: S310
        to.write_bytes(answer.read())
    check(to.stat().st_size > 10_000_000, "the administrator gets the setup file for one employee")


def work_as_employee(owner: Api, employee: str, setup: Path) -> None:
    from pywinauto import Desktop
    from pywinauto.keyboard import send_keys

    link = owner.call("POST", "/devices/enrollments", {"employee_id": employee})["link"]
    download(owner, link, setup)
    desktop = Desktop(backend="uia")
    subprocess.Popen([setup])
    wizard = desktop.window(title_re="Setup - WorkPulse Agent.*", control_type="Window")
    for name in ("Install", "Finish"):
        button = wizard.child_window(title_re=f"&?{name}", control_type="Button")
        button.wait("ready", timeout=120)
        button.click_input()
    check(True, "the setup needs two clicks")
    window = desktop.window(title="WorkPulse", control_type="Window")
    window.wait("ready", timeout=60)

    def shows(text: str) -> Callable[[], bool]:
        return lambda: any(text in label.window_text() for label in window.descendants())

    def press(place: Any, button: str) -> None:
        """With the mouse, because a button that opens another window does not answer otherwise."""
        place.set_focus()
        place.child_window(title=button, control_type="Button").click_input()

    form = window.child_window(title="Link this computer", control_type="Window")
    agree = form.child_window(title="I understand, link this computer", control_type="Button")
    agree.wait("ready", timeout=30)
    check(True, "the notice opens by itself")
    press(form, "Cancel")
    eventually("without consent, the agent records nothing", shows("Recording is off"))
    press(window, "Link this computer…")
    agree.wait("ready", timeout=30)
    notice = " ".join(label.window_text() for label in form.descendants(control_type="Text"))
    check(
        "Lotus Support" in notice
        and "Ravi Kumar" in notice
        and "picture of your screens" in notice,
        "the employee reads who records what, before anything is sent",
    )
    check(owner.call("GET", "/devices")["total"] == 0, "the computer is not linked before that")
    waiting = Path(os.environ["LOCALAPPDATA"]) / "WorkPulse" / "link.dat"
    check(waiting.exists(), "the link waits for the employee")
    agreed = time.monotonic()
    press(form, "I understand, link this computer")
    eventually("the agent says that recording is on", shows("Recording is on"))
    device = owner.call("GET", "/devices")["items"][0]
    check((device["status"], device["employee_name"]) == ("online", "Ravi Kumar"), "it is linked")
    check(not waiting.exists(), "the used link is gone")
    eventually(
        "the dashboard shows what the employee does",
        lambda: owner.call("GET", "/live")["items"][0]["state"] in ("active", "idle"),
        120,
    )
    print(f"That took {time.monotonic() - agreed:.0f} seconds from the consent.")

    now = datetime.now(UTC)
    days = f"first_day={(now - timedelta(1)).date()}&last_day={(now + timedelta(1)).date()}"

    notepad = subprocess.Popen(["notepad.exe"])
    time.sleep(3)
    typed = f"secret {uuid.uuid4().hex}"

    def pictures() -> Any:
        send_keys(typed, with_spaces=True)  # Somebody is at the keyboard.
        return owner.call("GET", f"/screenshots?{days}")["items"]

    found = eventually("a picture of the screen arrives", pictures, 150)
    opened = owner.call("POST", "/screenshots/open", {"ids": [found[0]["id"]]})
    with urllib.request.urlopen(opened["images"][0]["url"], timeout=20) as answer:
        check(answer.read(3) == b"\xff\xd8\xff", "the owner can open it")
    check(found[0]["width"] >= 640, "it has the size of a screen")

    live = owner.call("GET", "/live")["items"][0]
    check(live["state"] == "active", "the live page shows the employee as active")
    press(window, "Start a break")
    eventually("the agent shows the break", shows("You are on a break"))
    eventually(
        "so does the live page",
        lambda: owner.call("GET", "/live")["items"][0]["state"] == "break",
    )
    taken = owner.call("GET", f"/screenshots?{days}")["total"]
    time.sleep(75)
    check(
        owner.call("GET", f"/screenshots?{days}")["total"] == taken, "no picture during the break"
    )
    press(window, "End the break")
    eventually("recording goes on after the break", shows("Recording is on"))
    edge = Path(os.environ["PROGRAMFILES(X86)"]) / "Microsoft/Edge/Application/msedge.exe"
    browser = subprocess.Popen(
        [
            edge,
            f"--user-data-dir={Path(tempfile.gettempdir()) / uuid.uuid4().hex}",
            "--no-first-run",
            "--host-resolver-rules=MAP shop.example 127.0.0.1",
            f"http://shop.example:{PORT}/health/live?private=words",
        ]
    )
    time.sleep(25)
    subprocess.run(["taskkill", "/F", "/T", "/PID", str(browser.pid)], capture_output=True)
    time.sleep(6)

    done = subprocess.run([PROGRAM, "--quit"], timeout=30)
    check(done.returncode == 0, "the agent ends in order")
    notepad.kill()
    subprocess.run(["taskkill", "/F", "/IM", "Notepad.exe"], capture_output=True)

    check(
        owner.call("GET", "/devices")["items"][0]["status"] == "offline",
        "the server knows at once that the agent stopped",
    )
    programs = owner.call("GET", f"/activity/applications?{days}")
    print(programs)
    check(any("notepad" in p["name"].lower() for p in programs), "the program in use was recorded")
    websites = owner.call("GET", f"/activity/websites?{days}")
    print(websites)
    check([w["name"] for w in websites] == ["shop.example"], "the website is there by its domain")
    (today, *_) = (d for d in owner.call("GET", f"/attendance/{employee}?{days}") if d["first_in"])
    print(today)
    check(
        today["active_seconds"] > 30 and today["break_seconds"] > 60, "active time and break count"
    )
    line = json.dumps(
        [
            owner.call("GET", f"/activity/timeline?employee_id={employee}&day={today['day']}"),
            owner.call("GET", f"/devices/{device['id']}"),
        ]
    )
    check(typed not in line and typed.split()[1] not in line, "what was typed is nowhere")
    check("private=words" not in line, "and neither is the address of the page")
    logs = Path(os.environ["LOCALAPPDATA"]) / "WorkPulse" / "logs"
    written = "".join(p.read_text("utf-8") for p in logs.glob("*.log"))
    check("crashed" not in written, "the log of the agent has no crash")
    check(typed.split()[1] not in written and link.split("=")[1] not in written, "nor any secret")


def main() -> None:
    setup = Path(sys.argv[1]).resolve()
    processes: list[subprocess.Popen[bytes]] = []
    # Not mkdtemp: its folder is closed to PostgreSQL, which gives up the rights of an administrator.
    folder = Path(tempfile.gettempdir()) / f"workpulse-{uuid.uuid4().hex[:8]}"
    folder.mkdir()
    done = False
    try:
        start_server(setup, folder, processes)
        eventually("the server runs", ready)
        owner, employee = make_organization()
        work_as_employee(owner, employee, folder / "WorkPulse setup - Ravi Kumar (1).exe")
        run_silently(PROGRAM.parent / "unins000.exe")
        done = True
    finally:
        if not done:
            with contextlib.suppress(Exception):
                from pywinauto import Desktop

                for window in Desktop(backend="uia").windows():
                    texts = [part.window_text() for part in window.descendants()[:60]]
                    print("== window", window.window_text(), [text for text in texts if text])
            logs = [*folder.glob("p*.log")]
            logs += (Path(os.environ.get("LOCALAPPDATA", "/")) / "WorkPulse" / "logs").glob("*")
            for log in logs:
                print(f"== {log.name}\n" + log.read_text("utf-8", "replace")[-4000:])
        for process in processes:
            process.kill()
        stop = Path(os.environ["PGBIN"]) / "pg_ctl"
        subprocess.run([stop, "-D", folder / "database", "-m", "immediate", "stop"])


if __name__ == "__main__":
    if sys.argv[1:] == ["--serve"]:
        sys.path.insert(0, str(ROOT / "backend"))
        serve()
    else:
        main()
