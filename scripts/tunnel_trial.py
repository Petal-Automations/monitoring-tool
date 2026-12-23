import subprocess, sys, time
import httpx
from datetime import UTC, datetime, timedelta
from security_check import Account, check, failures

web = httpx.Client(base_url="http://localhost:8080", timeout=20)
owner = Account(web, "http://localhost:8025", "tunnel")
def call(m, p, b=None):
    r = web.request(m, "/api/v1" + p, json=b, headers=owner.headers()); r.raise_for_status(); return r.json() if r.content else None
pol = call("GET", "/policies")[0]
call("PATCH", f"/policies/{pol['id']}", dict(record_activity=True, record_applications=True, record_websites=True, take_screenshots=True, screenshot_seconds=60, only_scheduled_hours=False))
emp = call("POST", "/employees", {"full_name": "Ravi Kumar", "work_email": "ravi@example.com"})
link = call("POST", "/devices/enrollments", {"employee_id": emp["id"]})["link"]
base = link.split("/link-computer")[0]
check("the link names the tunnel", base.endswith(".trycloudflare.com"), base)
__import__("os").makedirs("/tmp/agentdata", exist_ok=True)
agent = subprocess.Popen(["dotnet", "/tmp/agent/WorkPulse.Agent.Harness.dll", "/tmp/agentdata", link], stdin=subprocess.PIPE, text=True)
time.sleep(8)
now = datetime.now(UTC); days = f"first_day={(now-timedelta(1)).date()}&last_day={(now+timedelta(1)).date()}"
found = []
for _ in range(40):
    agent.stdin.write("work excel.exe shop.example\n"); agent.stdin.flush(); time.sleep(3)
    found = call("GET", f"/screenshots?{days}")["items"]
    if found: break
dev = call("GET", "/devices")["items"]
check("linked and online", dev and dev[0]["status"] == "online", dev)
live = call("GET", "/live")["items"]
check("live page shows active", live and live[0]["state"] == "active", live)
check("a picture arrived through the tunnel", bool(found), found)
if found:
    url = call("POST", "/screenshots/open", {"ids": [found[0]["id"]]})["images"][0]["url"]
    check("the owner opens it at localhost", url.startswith("http://localhost:8080/") and httpx.get(url).content[:3] == b"\xff\xd8\xff", url.split("?")[0])
    r = httpx.get(url.replace("http://localhost:8080", base)); check("not through the tunnel", r.status_code == 403, r.status_code)
out = httpx.Client(base_url=base, timeout=20)
for m, p in [("GET","/login"),("GET","/app"),("POST","/api/v1/auth/login"),("POST","/api/v1/auth/register"),("GET","/api/v1/devices"),("GET","/api/docs"),("GET","/api/openapi.json"),("POST","/api/v1/devices/enrollments"),("GET","/api/v1/devices/%2e%2e/auth/me"),("GET","/workpulse-private/"),("GET","/health/ready"),("GET","/metrics"),("GET",f"/api/v1/devices/{dev[0]['id']}")]:
    r = out.request(m, p); check(f"closed: {m} {p}", r.status_code in (400,403,404) and "Not found" in r.text or r.status_code in (400,403), f"{r.status_code} {r.text[:60]}")
agent.stdin.write("quit\n"); agent.stdin.flush(); agent.wait(20); time.sleep(1)
check("offline after quit", call("GET", "/devices")["items"][0]["status"] == "offline")
apps = call("GET", f"/activity/applications?{days}"); check("programs arrived", bool(apps), apps)
sys.exit(1 if failures else 0)
