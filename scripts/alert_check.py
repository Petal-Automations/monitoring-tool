"""Stop the API, and check that an alert arrives by email, and another email when it is back.

docker compose -f compose.yaml -f compose.monitoring.yaml up -d --wait, then:
uv run --no-project --with httpx --with pyjwt python scripts/alert_check.py

It takes about five minutes, because the alert waits for two. Set COMPOSE_FILE to the same files.
"""

import argparse
import sys

import httpx
from failure_check import compose, eventually
from security_check import check, failures


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prometheus", default="http://localhost:9090")
    parser.add_argument("--grafana", default="http://localhost:3001")
    parser.add_argument("--mail", default="http://localhost:8025", help="address of Mailpit")
    given = parser.parse_args()

    def ask(query: str) -> list[dict[str, object]]:
        answer = httpx.get(f"{given.prometheus}/api/v1/query", params={"query": query})
        found: list[dict[str, object]] = answer.raise_for_status().json()["data"]["result"]
        return found

    def mails(word: str) -> int:
        query = {"query": f'to:operators@workpulse.invalid subject:"{word}" subject:WorkPulseApiDown'}
        return int(httpx.get(f"{given.mail}/api/v1/search", params=query).json()["messages_count"])

    before = {word: mails(word) for word in ("FIRING", "RESOLVED")}
    check("Prometheus gets numbers", eventually(lambda: bool(ask("workpulse_part_up == 1")), 60))
    rules = httpx.get(f"{given.prometheus}/api/v1/rules").json()["data"]["groups"][0]["rules"]
    wrong = [rule["name"] for rule in rules if rule["health"] == "err"]
    check(f"{len(rules)} rules work", bool(rules) and not wrong, wrong)
    board = httpx.get(f"{given.grafana}/api/dashboards/uid/workpulse")
    panels = board.json()["dashboard"]["panels"] if board.is_success else []
    check("Grafana has the dashboard", bool(panels), board.text[:200])
    broken = []
    for panel in panels:
        for target in panel.get("targets", []):
            query = target["expr"].replace("$namespace", "workpulse").replace("$__rate_interval", "1m")
            if httpx.get(f"{given.prometheus}/api/v1/query", params={"query": query}).status_code != 200:
                broken.append(panel["title"])
    check("Prometheus understands every panel", not broken, broken)
    compose("stop", "api")
    try:
        check(
            "an email says that the API is down", eventually(lambda: mails("FIRING") > before["FIRING"], 240)
        )
    finally:
        compose("start", "api")
    check("an email says that it is back", eventually(lambda: mails("RESOLVED") > before["RESOLVED"], 240))
    print(f"\n{len(failures)} checks failed." if failures else "\nAll checks passed.")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
