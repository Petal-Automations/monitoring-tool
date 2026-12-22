"""What people can be told about, who may know it, and the words for it."""

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date
from typing import Any, Literal

from app.organizations.permissions import Permission

Kind = Literal[
    "device_linked",
    "device_problem",
    "device_silent",
    "attendance_summary",
    "subscription",
    "support_access",
    "report_ready",
]
Params = Mapping[str, Any]

PROBLEMS = {
    "clock_wrong": "The clock of the computer is wrong. Reported times are corrected.",
    "events_waiting": "Many records are waiting on the computer and have not arrived yet.",
    "events_lost": "Records were lost, so some working time can be missing.",
    "agent_error": "The agent reports an error, so some data can be missing.",
}
REPORT_NAMES = {
    "attendance": "attendance report",
    "working_hours": "working hours report",
    "active_idle": "active and idle time report",
    "overtime": "overtime report",
    "applications": "application report",
    "websites": "website report",
    "teams": "team report",
    "departments": "department report",
    "screenshots": "screenshot report",
    "devices": "computer report",
    "subscription": "subscription report",
    "ai_summary": "AI summary",
}


@dataclass(frozen=True)
class Message:
    title: str
    text: str
    # The page in the application that shows more.
    path: str


def day(value: str) -> str:
    found = date.fromisoformat(value)
    return f"{found.day} {found:%B %Y}"


def _people(count: int, what: str) -> str:
    return f"{count} {'person' if count == 1 else 'people'} {what}"


def _device_linked(p: Params) -> Message:
    return Message(
        f"New computer of {p['employee']}",
        f"{p['employee']} linked the computer {p['device']} and accepted what it records.",
        "/app/devices",
    )


def _device_problem(p: Params) -> Message:
    return Message(
        f"Problem on a computer of {p['employee']}",
        f"{p['device']}: {PROBLEMS[p['issue']]}",
        "/app/devices",
    )


def _device_silent(p: Params) -> Message:
    return Message(
        f"No contact with a computer of {p['employee']}",
        f"{p['device']} was last in contact on {day(p['last_seen'])}. It can simply be switched "
        "off, for example during a holiday.",
        "/app/devices",
    )


def _attendance_summary(p: Params) -> Message:
    parts = []
    if p["late"]:
        parts.append(_people(p["late"], "came late"))
    if p["absent"]:
        parts.append(_people(p["absent"], "recorded no attendance"))
    return Message(
        f"Attendance on {day(p['day'])}",
        f"{' and '.join(parts)}. A computer that was offline can still send its records later.",
        f"/app/attendance?day={p['day']}",
    )


def _subscription(p: Params) -> Message:
    plan, until = p["plan"], day(p["until"])
    title, text = {
        "ending": (
            f"Your {plan} access ends on {until}",
            "Choose a plan before that day, so that recording continues without a gap.",
        ),
        "payment_failed": (
            "A payment for WorkPulse AI did not work",
            "The payment provider tries again. Check your payment method, so that recording "
            "continues.",
        ),
        "ended": (
            "Your WorkPulse AI subscription has ended",
            "Everything recorded so far stays readable. Nothing new is recorded until you choose "
            "a plan.",
        ),
    }[p["event"]]
    return Message(title, text, "/app/billing")


def _support_access(p: Params) -> Message:
    return Message(
        "WorkPulse staff ask to look into your organization",
        f"Reason: {p['reason']}\nDuration: {p['hours']} hours from the moment you allow it. "
        "Without your answer nobody gets access.",
        "/app/support-access",
    )


def _report_ready(p: Params) -> Message:
    name = REPORT_NAMES[p["report"]]
    days = day(p["first_day"])
    if p["last_day"] != p["first_day"]:
        days += f" to {day(p['last_day'])}"
    path = "/app/ai" if p["report"] == "ai_summary" else "/app/reports"
    if p.get("failed"):
        return Message(
            f"Your scheduled {name} could not be made",
            f"It was about {days}. The page shows the reason.",
            path,
        )
    return Message(f"Your {name} is ready", f"It is about {days}.", path)


@dataclass(frozen=True)
class KindInfo:
    describe: Callable[[Params], Message]
    # Who may know it. Checked again before an email leaves and whenever the page is opened.
    needs: Permission
    in_app: bool = True
    email: bool = False


KINDS: dict[str, KindInfo] = {
    "device_linked": KindInfo(_device_linked, Permission.DEVICES_MANAGE),
    "device_problem": KindInfo(_device_problem, Permission.DEVICES_MANAGE),
    "device_silent": KindInfo(_device_silent, Permission.DEVICES_MANAGE),
    "attendance_summary": KindInfo(_attendance_summary, Permission.ATTENDANCE_READ),
    "subscription": KindInfo(_subscription, Permission.BILLING_READ, email=True),
    "support_access": KindInfo(_support_access, Permission.SUPPORT_MANAGE, email=True),
    "report_ready": KindInfo(_report_ready, Permission.REPORTS_CREATE, email=True),
}


def allowed_kinds(permissions: frozenset[Permission]) -> list[str]:
    return [k for k, info in KINDS.items() if info.needs in permissions]
