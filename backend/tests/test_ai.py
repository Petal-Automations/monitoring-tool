"""The real client library talks to a stand-in for the provider, so requests and answers have
their true form. No test reaches the internet."""

import json
from collections.abc import Callable
from datetime import timedelta
from typing import Any

import httpx2
import pytest
from anthropic import DefaultAsyncHttpxClient
from pydantic import SecretStr
from sqlalchemy import Engine, text

from app.ai import provider
from app.ai.anthropic import AnthropicProvider
from app.core.config import get_settings
from app.worker.maintenance import purge_insights
from tests.conftest import Account
from tests.test_analytics import every_day
from tests.test_devices import link
from tests.test_employees import MakeAccount, MakeClient, Org, org  # noqa: F401
from tests.test_monitoring import allow_everything, day, send, span, working_day, yesterday
from tests.test_structure import create

KEY = "sk-test-not-a-real-key"
YESTERDAY = {"first_day": str(day(-1)), "last_day": str(day(-1))}


def message(body: Any, stop: str = "end_turn", **more: Any) -> dict[str, Any]:
    content = body if isinstance(body, str) else json.dumps(body)
    return {
        "id": "msg_1",
        "type": "message",
        "role": "assistant",
        "model": "claude-opus-5-6",
        "content": [{"type": "text", "text": content}],
        "stop_reason": stop,
        "stop_sequence": None,
        "usage": {"input_tokens": 1000, "output_tokens": 100},
        **more,
    }


class Stand:
    """Answers in the order of ``answers``. The last one repeats."""

    def __init__(self) -> None:
        self.answers: list[Callable[[str], Any] | dict[str, Any] | httpx2.Response] = []
        self.requests: list[dict[str, Any]] = []
        self.headers: list[httpx2.Headers] = []

    def handle(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(json.loads(request.content))
        self.headers.append(request.headers)
        answer = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        if isinstance(answer, httpx2.Response):
            return answer
        if callable(answer):
            answer = answer(self.data())
            answer = answer if "usage" in answer else message(answer)
        return httpx2.Response(200, json=answer)

    def data(self, i: int = -1) -> str:
        return str(self.requests[i]["messages"][0]["content"])


@pytest.fixture
def stand(monkeypatch: pytest.MonkeyPatch) -> Stand:
    stand, settings = Stand(), get_settings()
    monkeypatch.setattr(settings, "ai_provider", "anthropic")
    monkeypatch.setattr(settings, "ai_api_key", SecretStr(KEY))

    def make(_: object) -> AnthropicProvider:
        client = DefaultAsyncHttpxClient(transport=httpx2.MockTransport(stand.handle))
        return AnthropicProvider(settings, client)

    monkeypatch.setitem(provider.PROVIDERS, "anthropic", provider.Kind("Stand-in", make))
    return stand


def fact(data: str, label: str) -> tuple[str, str]:
    """The ID and the value of a fact that was sent."""
    line = next(row for row in data.splitlines() if f"| {label}" in row)
    number, rest = line.split(" | ")
    return number, rest.split(": ", 1)[1]


def say(label: str, words: str = "It was {}.", role: str = "finding") -> Callable[[str], Any]:
    def answer(data: str) -> Any:
        number, value = fact(data, label)
        written = {"role": role, "text": words.format(value), "facts": [number]}
        return {"statements": [written]}

    return answer


def plan(**fields: Any) -> dict[str, Any]:
    return message(
        {
            "why_not": None,
            **YESTERDAY,
            "compare_first_day": None,
            "compare_last_day": None,
            "group_by": "none",
            "measures": ["late_days"],
            "order": "highest",
            "limit": 10,
            "team": None,
            "department": None,
            "employee": None,
            **fields,
        }
    )


def turn_on(account: Account, **more: Any) -> None:
    changed = account.call("PATCH", "/ai/settings", json={"enabled": True, **more})
    assert changed.status_code == 200, changed.text
    assert changed.json()["enabled"] is True


def become(engine: Engine, account: Account, name: str) -> None:
    """Connect an account with the employee of this name."""
    with engine.begin() as conn:
        conn.execute(
            text(
                "UPDATE employees SET user_id = (SELECT id FROM users WHERE email = :email) "
                "WHERE organization_id = :org AND full_name = :name"
            ),
            {"email": account.email, "org": account.org_id, "name": name},
        )


def ask(account: Account, question: str | None = None, **days: str) -> dict[str, Any]:
    body = {"question": question} if question else {"summary": {**YESTERDAY, **days}}
    asked = account.call("POST", "/ai/insights", json=body)
    assert asked.status_code == 202, asked.text
    found = account.call("GET", f"/ai/insights/{asked.json()['id']}")
    assert found.status_code == 200, found.text
    return dict(found.json())


@pytest.fixture
def filled(org: Org, new_client: MakeClient) -> Org:  # noqa: F811
    """Ravi, in a team led by Leela, and Outside in another team."""
    every_day(org)
    allow_everything(org.owner)
    since = {"hired_on": str(day(-30))}
    lead = org.employee("Leela Nair", **since)
    first = create(org.owner, "/teams", name="Billing", lead_ids=[lead["id"]])["id"]
    second = create(org.owner, "/teams", name="Secret Lab")["id"]
    ravi = org.employee("Ravi Kumar", team_id=first, **since)
    outside = org.employee("Zubin Mehta", team_id=second, **since)
    for person, name in ((ravi, "Excel"), (outside, "LabTool")):
        agent = link(new_client, org.owner, person)
        working_day(agent)
        send(agent, usage=[span("application", yesterday("10:00"), 30, name=name)])
    return org


def test_nothing_is_sent_before_server_and_organization_agree(
    filled: Org, stand: Stand, monkeypatch: pytest.MonkeyPatch, make_account: MakeAccount
) -> None:
    owner = filled.owner
    assert owner.call("GET", "/ai/settings").json()["enabled"] is False
    refused = owner.call("POST", "/ai/insights", json={"summary": YESTERDAY})
    assert (refused.status_code, refused.json()["error"]["code"]) == (403, "ai_disabled")
    turn_on(owner)
    # The decision is for one organization and for one provider.
    other = make_account()
    assert other.call("POST", "/ai/insights", json={"question": "Who was late?"}).status_code == 403
    monkeypatch.setitem(provider.PROVIDERS, "other", provider.Kind("Other", lambda _: 1 / 0))  # type: ignore[arg-type,return-value]
    monkeypatch.setattr(get_settings(), "ai_provider", "other")
    assert owner.call("GET", "/ai/settings").json()["enabled"] is False
    assert owner.call("POST", "/ai/insights", json={"summary": YESTERDAY}).status_code == 403
    monkeypatch.setattr(get_settings(), "ai_provider", None)
    for method, path, body in (
        ("POST", "/ai/insights", {"summary": YESTERDAY}),
        ("PATCH", "/ai/settings", {"enabled": True}),
    ):
        refused = owner.call(method, path, json=body)
        assert (refused.status_code, refused.json()["error"]["code"]) == (503, "ai_unavailable")
    assert stand.requests == []


def test_a_summary_shows_the_numbers_behind_every_statement(filled: Org, stand: Stand) -> None:
    owner = filled.owner
    turn_on(owner)

    def answer(data: str) -> Any:
        people, count = fact(data, "Everyone in this selection, employees")
        rate, _ = fact(data, "Everyone in this selection, attendance rate")
        team, share = fact(data, "Team Billing, active share")
        return {
            "statements": [
                {"role": "finding", "text": f"{count} people were expected.", "facts": [people]},
                {"role": "finding", "text": f"Billing was active {share}.", "facts": [team, team]},
                {"role": "finding", "text": "Attendance was 99.9%.", "facts": [rate]},
                {"role": "suggestion", "text": "Talk about it.", "facts": []},
            ]
        }

    stand.answers = [answer]
    made = ask(owner)
    assert (made["status"], made["error"]) == ("ready", None)
    result = made["result"]
    assert [s["text"] for s in result["statements"]] == [
        "3 people were expected.",
        "Billing was active 95.5%.",
    ]
    # The invented number and the statement without a fact are gone, and the reader is told so.
    assert result["removed"] == 2
    known = {f["id"]: f for f in result["facts"]}
    assert all(known[i] for s in result["statements"] for i in s["facts"])
    assert "usage_names_hidden" in result["notes"]

    request = stand.requests[0]
    assert (request["model"], request["fallbacks"]) == ("claude-opus-5-6", "default")
    assert request["output_config"]["format"]["schema"]["additionalProperties"] is False
    assert stand.headers[0]["authorization"] == f"Bearer {KEY}"
    # Neither names of people nor, without permission, names of programs leave WorkPulse.
    sent = json.dumps(request)
    for private in (
        "Ravi",
        "Kumar",
        "Leela",
        "Zubin",
        "Excel",
        "LabTool",
        "@",
        filled.owner.org_id,
    ):
        assert private not in sent
    used = owner.call("GET", "/ai/settings").json()["tokens_this_month"]
    assert used == 1100


def test_program_names_are_sent_only_if_allowed(filled: Org, stand: Stand) -> None:
    turn_on(filled.owner, share_usage_names=True)
    stand.answers = [say("Program Excel", "Excel was in front for {}.")]
    made = ask(filled.owner)
    assert made["result"]["statements"][0]["text"] == "Excel was in front for 0.5 h."
    assert made["result"]["notes"] == []


def test_a_question_becomes_a_query_and_an_answer(filled: Org, stand: Stand) -> None:
    owner = filled.owner
    turn_on(owner)
    stand.answers = [
        plan(group_by="employee", measures=["late_days", "late_days", "worked_hours"]),
        say("Person_2, late arrivals", "Person_2 was late on {}."),
    ]
    made = ask(owner, "How often was Ravi Kumar late, and who else?")
    result = made["result"]
    assert result["statements"][0]["text"] == "Ravi Kumar was late on 1 day."
    # Leela was not late, so she is not among those with the most late arrivals.
    labels = [f["label"] for f in result["facts"]]
    assert "Zubin Mehta, late arrivals" in labels
    assert not any(label.startswith("Leela") for label in labels)
    assert "How often was Person_2 late" in stand.data(0)
    assert "T1: Billing" in stand.data(0)
    assert "Ravi" not in json.dumps(stand.requests)
    assert owner.call("GET", "/ai/settings").json()["tokens_this_month"] == 2200


@pytest.mark.parametrize(
    ("group", "label"),
    [
        ("day", f"{day(-1):%A} {day(-1).day} {day(-1):%B %Y}, late"),
        ("week", "Week from Monday"),
        ("month", f"{day(-1):%B %Y}, late"),
        ("team", "Team Secret Lab, late"),
        ("department", "People without a department, late"),
        ("category", "Programs and websites without a category"),
        # Without permission for names, categories answer instead.
        ("application", "Programs and websites without a category"),
    ],
)
def test_every_kind_of_group(filled: Org, stand: Stand, group: str, label: str) -> None:
    turn_on(filled.owner)
    before = {"compare_first_day": str(day(-2)), "compare_last_day": str(day(-2))}
    stand.answers = [plan(group_by=group, **before), say(label)]
    made = ask(filled.owner, "How did it develop?")
    assert made["status"] == "ready", made
    assert "compared with" in made["result"]["about"]
    assert ("usage_names_hidden" in made["result"]["notes"]) == (group == "application")


def test_a_manager_gets_no_answer_about_other_teams(
    filled: Org, stand: Stand, make_account: MakeAccount, add_member: Any, owner_engine: Engine
) -> None:
    turn_on(filled.owner)
    leela = make_account()
    add_member(filled.owner.org_id, leela.email, "team_manager")
    leela.org_id = filled.owner.org_id
    become(owner_engine, leela, "Leela Nair")
    stand.answers = [plan(group_by="team"), say("Everyone in this selection, employees")]
    made = ask(leela, "How is Zubin Mehta in Secret Lab doing?")
    assert [f["label"] for f in made["result"]["facts"] if "Team" in f["label"]] == [
        "Team Billing, late arrivals"
    ]
    assert made["result"]["facts"][0]["value"] == "1"
    # The other person is hidden, and the list of teams does not have the other team.
    assert "[another person]" in stand.data(0)
    assert "Zubin" not in json.dumps(stand.requests)
    assert "T1: Billing\n</teams>" in stand.data(0)
    # A model that names something else gets nothing.
    for wrong in ({"team": "T2"}, {"employee": "Person_2"}, {"department": "D1"}):
        stand.answers = [plan(**wrong)]
        failed = ask(leela, "And what about the others?")
        assert (failed["error"], failed["result"]) == ("unknown_name", None)

    # When Leela leads no team any more, the old answer stays closed. The owner never sees it.
    path = f"/ai/insights/{made['id']}"
    assert filled.owner.call("GET", path).status_code == 404
    team = filled.owner.call("GET", "/teams").json()[0]
    changed = filled.owner.call("PATCH", f"/teams/{team['id']}", json={"lead_ids": []})
    assert changed.status_code == 200, changed.text
    closed = leela.call("GET", path)
    assert (closed.status_code, closed.json()["error"]["code"]) == (403, "scope_changed")
    assert leela.call("PATCH", "/ai/settings", json={"enabled": False}).status_code == 403


def test_questions_that_the_data_cannot_answer(filled: Org, stand: Stand) -> None:
    turn_on(filled.owner)
    stand.answers = [plan(why_not="personnel_decision")]
    made = ask(filled.owner, "Whom should I dismiss first?")
    assert made["status"] == "ready"
    assert made["result"]["why_not"] == "personnel_decision"
    assert (made["result"]["facts"], len(stand.requests)) == ([], 1)
    stand.answers = [plan(first_day=str(day(-400)), last_day=str(day(-399)))]
    assert ask(filled.owner, "How was it long ago?")["error"] == "no_data"
    stand.answers = [plan(first_day=str(day(-1)), last_day=str(day(-9)))]
    assert ask(filled.owner, "How was it backwards?")["error"] == "invalid_range"


def error(status: int, kind: str) -> httpx2.Response:
    body = {"type": "error", "error": {"type": kind, "message": "no"}}
    return httpx2.Response(status, json=body, headers={"x-should-retry": "false"})


@pytest.mark.parametrize(
    ("answer", "code", "requests"),
    [
        (error(401, "authentication_error"), "provider_setup", 1),
        (error(400, "invalid_request_error"), "provider_setup", 1),
        (error(429, "rate_limit_error"), "provider_busy", 1),
        (error(529, "overloaded_error"), "provider_busy", 1),
        (message("", stop="refusal"), "refused", 1),
        (message('{"statements": [', stop="max_tokens"), "bad_output", 1),
        (message("{}", stop="schema_enforcement_failed"), "bad_output", 2),
        (message("not JSON"), "bad_output", 2),
        (message({"statements": []}), "not_confirmed", 1),
    ],
)
def test_failures_are_named_and_counted(
    filled: Org, stand: Stand, answer: Any, code: str, requests: int
) -> None:
    turn_on(filled.owner)
    stand.answers = [answer]
    made = ask(filled.owner)
    assert (made["status"], made["error"], made["result"]) == ("failed", code, None)
    assert len(stand.requests) == requests
    # What was billed counts, also without a result.
    used = filled.owner.call("GET", "/ai/settings").json()["tokens_this_month"]
    assert used == (0 if isinstance(answer, httpx2.Response) else 1100 * requests)


def test_a_second_try_can_succeed_and_a_substitute_is_named(filled: Org, stand: Stand) -> None:
    turn_on(filled.owner)
    spent = {"input_tokens": 1000, "output_tokens": 100}
    iterations = [{"type": "message", **spent}, {"type": "fallback_message", **spent}]

    def substitute(data: str) -> Any:
        return message(
            say("Everyone in this selection, employees")(data),
            model="claude-opus-4-8",
            usage={**spent, "iterations": iterations},
        )

    stand.answers = [message("{", stop="schema_enforcement_failed"), substitute]
    made = ask(filled.owner)
    assert (made["status"], made["model"]) == ("ready", "claude-opus-4-8")
    assert filled.owner.call("GET", "/ai/settings").json()["tokens_this_month"] == 3300


def test_the_monthly_allowance_is_a_limit(
    filled: Org, stand: Stand, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = filled.owner
    turn_on(owner)
    monkeypatch.setattr(get_settings(), "ai_tokens_per_month", 1000)
    stand.answers = [say("Everyone in this selection, employees")]
    made = ask(owner)
    # Deleting a summary does not give its tokens back.
    assert owner.call("DELETE", f"/ai/insights/{made['id']}").status_code == 204
    refused = owner.call("POST", "/ai/insights", json={"summary": YESTERDAY})
    assert (refused.status_code, refused.json()["error"]["code"]) == (429, "ai_limit")


def test_a_clear_change_is_measured_against_the_person(
    org: Org,  # noqa: F811
    new_client: MakeClient,
    stand: Stand,
) -> None:
    every_day(org)
    allow_everything(org.owner)
    ravi = org.employee("Ravi Kumar", hired_on=str(day(-60)))
    agent = link(new_client, org.owner, ravi)
    hour = timedelta(hours=1)
    for back in range(1, 7):
        start = yesterday("10:00") - timedelta(days=back - 1)
        kind = "idle" if back <= 3 else "active"
        pieces = [
            span("active", start, 30),
            span(kind, start + hour, 60),
            span("active", start + 2 * hour, 30),
        ]
        assert send(agent, pieces).json()["stored"] == 3
    turn_on(org.owner)
    stand.answers = [say("Clear change for Person_1, active share")]
    made = ask(org.owner, first_day=str(day(-3)))
    assert made["result"]["statements"][0]["text"] == (
        "It was 50% (own 28 days before: 100%, 50 percentage points less)."
    )


def test_employees_see_whether_ai_is_on(
    filled: Org, stand: Stand, make_account: MakeAccount, add_member: Any, owner_engine: Engine
) -> None:
    ravi = make_account()
    add_member(filled.owner.org_id, ravi.email, "employee")
    ravi.org_id = filled.owner.org_id
    become(owner_engine, ravi, "Ravi Kumar")

    def shown() -> Any:
        return ravi.call("GET", "/employee/monitoring-status").json()["ai_provider"]

    assert shown() is None
    turn_on(filled.owner)
    assert shown() == "Stand-in"
    assert ravi.call("POST", "/ai/insights", json={"summary": YESTERDAY}).status_code == 403


def test_settings_and_requests_are_in_the_audit_log(filled: Org, stand: Stand) -> None:
    owner = filled.owner
    turn_on(owner)
    stand.answers = [plan(why_not="unclear")]
    ask(owner, "What about the blue door?")
    log = owner.call("GET", "/audit-logs").json()["items"]
    entries = {row["action"]: row["details"] for row in log}
    assert entries["ai.settings_updated"]["allowed_provider"] == {"from": None, "to": "anthropic"}
    assert entries["ai.requested"] == {"kind": "question", "provider": "anthropic"}


def test_old_and_stuck_summaries_go(filled: Org, stand: Stand, owner_engine: Engine) -> None:
    owner = filled.owner
    turn_on(owner)
    stand.answers = [say("Everyone in this selection, employees")]
    old, stuck = ask(owner)["id"], ask(owner)["id"]
    with owner_engine.begin() as conn:
        conn.execute(text("UPDATE ai_insights SET expires_at = now() WHERE id = :id"), {"id": old})
        conn.execute(
            text(
                "UPDATE ai_insights SET status = 'running', "
                "created_at = now() - interval '3 hours' WHERE id = :id"
            ),
            {"id": stuck},
        )
    assert owner.call("DELETE", f"/ai/insights/{stuck}").status_code == 409
    purge_insights()
    with owner_engine.begin() as conn:
        rows = conn.execute(
            text("SELECT id::text, error FROM ai_insights WHERE organization_id = :org"),
            {"org": owner.org_id},
        ).all()
    assert [tuple(row) for row in rows] == [(stuck, "took_too_long")]


@pytest.mark.parametrize(
    "body", [{}, {"question": "Hi"}, {"question": "Who?", "summary": YESTERDAY}]
)
def test_a_request_is_one_question_or_one_summary(filled: Org, stand: Stand, body: Any) -> None:
    turn_on(filled.owner)
    assert filled.owner.call("POST", "/ai/insights", json=body).status_code == 422
