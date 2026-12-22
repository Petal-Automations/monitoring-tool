"""Stands in for the Messages API of Anthropic in browser tests. It has no intelligence.

It answers every plan with "late arrivals of each employee", and every text with the first and the
last fact, plus one statement with an invented number that WorkPulse has to leave out.
"""

import json
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


def plan(data: str) -> dict[str, object]:
    today = re.search(r"(\d{4}-\d\d-\d\d)</today>", data)
    assert today is not None
    return {
        "why_not": "personnel_decision" if "dismiss" in data else None,
        "first_day": today[1],
        "last_day": today[1],
        "compare_first_day": None,
        "compare_last_day": None,
        "group_by": "employee",
        "measures": ["present_days"],
        "order": "highest",
        "limit": 10,
        "team": None,
        "department": None,
        "employee": None,
    }


def text(data: str) -> dict[str, object]:
    rows = re.findall(r"^(F\d+) \| (.+): ([^:\n]+)$", data, re.MULTILINE)
    first, last = rows[0], rows[-1]
    return {
        "statements": [
            {"role": "finding", "text": f"{last[1]} is {last[2]}.", "facts": [last[0]]},
            {"role": "finding", "text": "Attendance was 12345%.", "facts": [first[0]]},
            {"role": "uncertain", "text": "This is a single day.", "facts": [first[0]]},
        ]
    }


class Handler(BaseHTTPRequestHandler):
    def do_POST(self) -> None:
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        data = body["messages"][0]["content"]
        answer = plan(data) if "</today>" in data else text(data)
        message = {
            "id": "msg_stand_in",
            "type": "message",
            "role": "assistant",
            "model": body["model"],
            "content": [{"type": "text", "text": json.dumps(answer)}],
            "stop_reason": "end_turn",
            "stop_sequence": None,
            "usage": {"input_tokens": len(data) // 4, "output_tokens": 100},
        }
        content = json.dumps(message).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 8900), Handler).serve_forever()  # noqa: S104
