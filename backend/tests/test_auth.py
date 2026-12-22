import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from typing import Any

import jwt
import pytest
from fastapi.testclient import TestClient
from kombu.exceptions import OperationalError
from sqlalchemy import Engine, text

from app.core.config import get_settings
from app.worker.celery_app import celery_app
from app.worker.maintenance import purge_expired_credentials
from tests.conftest import PASSWORD, Account, Mailbox, login, register

ADDRESS = "asha@example.com"


def actions(engine: Engine) -> list[str]:
    with engine.connect() as conn:
        return list(conn.scalars(text("SELECT action FROM audit_logs ORDER BY created_at, id")))


def refresh_cookie(client: TestClient) -> str:
    return next(c.value for c in client.cookies.jar if c.name == "wp_refresh" and c.value)


def refresh_with(client: TestClient, cookie: str) -> Any:
    client.cookies.clear()
    return client.post("/api/v1/auth/refresh", headers={"Cookie": f"wp_refresh={cookie}"})


def test_register_verify_login(client: Any, mailbox: Mailbox, owner_engine: Engine) -> None:
    assert register(client, "Asha@Example.com").status_code == 202
    blocked = login(client, ADDRESS)
    assert blocked.status_code == 403
    assert blocked.json()["error"]["code"] == "email_not_verified"

    token = mailbox.last_token(ADDRESS)
    assert client.post("/api/v1/auth/verify-email", json={"token": token}).status_code == 200
    again = client.post("/api/v1/auth/verify-email", json={"token": token})
    assert again.status_code == 400  # single use

    signed_in = login(client, ADDRESS)
    assert signed_in.status_code == 200
    cookie = signed_in.headers["set-cookie"]
    assert "HttpOnly" in cookie
    assert "SameSite=strict" in cookie
    assert "Path=/api/v1/auth" in cookie

    headers = {"Authorization": f"Bearer {signed_in.json()['access_token']}"}
    me = client.get("/api/v1/auth/me", headers=headers).json()
    assert me["user"]["email"] == ADDRESS
    assert me["memberships"][0]["role_key"] == "owner"
    assert "auth.login" in actions(owner_engine)
    with owner_engine.connect() as conn:
        stored = conn.scalar(text("SELECT password_hash FROM users"))
        digests = list(conn.scalars(text("SELECT token_hash FROM user_tokens")))
    assert stored.startswith("$argon2id$")
    assert token not in digests


def test_register_does_not_reveal_known_addresses(client: Any, mailbox: Mailbox) -> None:
    first = register(client, ADDRESS)
    second = register(client, ADDRESS, org="Other")
    assert (first.status_code, first.json()) == (second.status_code, second.json())
    assert mailbox.messages[-1][1] == "You already have an account"


def test_verification_job_is_queued_after_commit(
    client: Any, monkeypatch: pytest.MonkeyPatch, owner_engine: Engine
) -> None:
    seen: list[int] = []

    def inspect(*_: Any, **__: Any) -> None:
        with owner_engine.connect() as conn:
            seen.append(conn.scalar(text("SELECT count(*) FROM users")))

    monkeypatch.setattr(celery_app, "send_task", inspect)
    register(client, ADDRESS)
    assert seen == [1]


def test_queue_outage_is_reported(client: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(*_: Any, **__: Any) -> None:
        raise OperationalError("broker down")

    monkeypatch.setattr(celery_app, "send_task", fail)
    response = client.post("/api/v1/auth/forgot-password", json={"email": ADDRESS})
    assert response.status_code == 503


@pytest.mark.parametrize(
    "password", ["short-1", "password123456", "aaaaaaaaaaaaaaaa", "xx-asha-xx-9-long"]
)
def test_weak_passwords_are_refused(client: Any, password: str) -> None:
    body = {
        "full_name": "Asha",
        "email": ADDRESS,
        "password": password,
        "organization_name": "Acme",
    }
    assert client.post("/api/v1/auth/register", json=body).status_code == 422


def test_failed_login_is_uniform_and_audited(
    make_account: Callable[..., Account], client: Any, owner_engine: Engine
) -> None:
    make_account(ADDRESS)
    wrong = login(client, ADDRESS, "Wrong-Password-123")
    unknown = login(client, "nobody@example.com", "Wrong-Password-123")
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json()["error"]["message"] == unknown.json()["error"]["message"]
    assert actions(owner_engine).count("auth.login_failed") == 2


def test_login_is_rate_limited(make_account: Callable[..., Account], client: Any) -> None:
    make_account(ADDRESS)
    codes = [login(client, ADDRESS, "Wrong-Password-123").status_code for _ in range(11)]
    assert codes == [401] * 10 + [429]
    limited = login(client, ADDRESS)  # the right password does not get past the limit either
    assert limited.status_code == 429
    assert int(limited.headers["retry-after"]) > 0


def test_forwarded_header_cannot_dodge_the_limit(client: Any) -> None:
    codes = [
        client.post(
            "/api/v1/auth/login",
            json={"email": f"x{i}@example.com", "password": "Wrong-Password-123"},
            headers={"X-Forwarded-For": f"10.0.0.{i}"},
        ).status_code
        for i in range(31)
    ]
    assert codes[-1] == 429


def test_refresh_rotates(make_account: Callable[..., Account]) -> None:
    account = make_account()
    before = refresh_cookie(account.client)
    response = account.client.post("/api/v1/auth/refresh")
    assert response.status_code == 200
    assert refresh_cookie(account.client) != before
    account.token = response.json()["access_token"]
    assert account.call("GET", "/auth/me").status_code == 200


def test_replay_after_the_successor_was_used_revokes_the_session(
    make_account: Callable[..., Account], owner_engine: Engine
) -> None:
    account = make_account()
    stolen = refresh_cookie(account.client)
    account.client.post("/api/v1/auth/refresh")
    account.client.post("/api/v1/auth/refresh")
    current = refresh_cookie(account.client)
    assert refresh_with(account.client, stolen).status_code == 401
    assert refresh_with(account.client, current).status_code == 401
    assert account.call("GET", "/auth/me").status_code == 401  # access token dies at once
    assert "auth.refresh_reuse_detected" in actions(owner_engine)


def test_late_replay_revokes_the_session(
    make_account: Callable[..., Account], owner_engine: Engine
) -> None:
    account = make_account()
    stolen = refresh_cookie(account.client)
    account.client.post("/api/v1/auth/refresh")
    with owner_engine.begin() as conn:
        conn.execute(text("UPDATE refresh_tokens SET used_at = used_at - interval '31 seconds'"))
    assert refresh_with(account.client, stolen).status_code == 401
    assert account.call("GET", "/auth/me").status_code == 401


def test_repeat_after_a_lost_response_keeps_the_session(
    make_account: Callable[..., Account],
) -> None:
    """A page reload can drop the response that carried the new cookie."""
    account = make_account()
    old = refresh_cookie(account.client)
    account.client.post("/api/v1/auth/refresh")
    lost = refresh_cookie(account.client)
    assert refresh_with(account.client, old).status_code == 200
    assert refresh_cookie(account.client) == lost
    assert account.client.post("/api/v1/auth/refresh").status_code == 200


def test_parallel_refresh_yields_one_chain(
    make_account: Callable[..., Account], new_client: Callable[[], TestClient]
) -> None:
    cookie = refresh_cookie(make_account().client)

    def exchange(_: int) -> str:
        client = new_client()
        assert refresh_with(client, cookie).status_code == 200
        return refresh_cookie(client)

    with ThreadPoolExecutor(4) as pool:
        assert len(set(pool.map(exchange, range(4)))) == 1


def test_untrusted_origin_cannot_use_the_cookie(make_account: Callable[..., Account]) -> None:
    client = make_account().client
    evil = client.post("/api/v1/auth/refresh", headers={"Origin": "https://evil.example"})
    assert evil.status_code == 403
    ok = client.post("/api/v1/auth/refresh", headers={"Origin": get_settings().public_web_url})
    assert ok.status_code == 200


def test_logout_revokes_immediately(make_account: Callable[..., Account]) -> None:
    account = make_account()
    cookie = refresh_cookie(account.client)
    assert account.call("POST", "/auth/logout").status_code == 204
    assert account.call("GET", "/auth/me").status_code == 401
    assert refresh_with(account.client, cookie).status_code == 401


def _forge(account: Account, **changes: Any) -> str:
    secret = changes.pop("secret", get_settings().jwt_secret.get_secret_value())
    algorithm = changes.pop("algorithm", "HS256")
    claims = jwt.decode(account.token, options={"verify_signature": False})
    return jwt.encode({**claims, **changes}, secret, algorithm=algorithm)


@pytest.mark.parametrize(
    "changes",
    [
        {"exp": datetime.now(UTC) - timedelta(seconds=5)},
        {"secret": "another-secret-another-secret-0000"},
        {"secret": "", "algorithm": "none"},
        {"aud": "something-else"},
        {"sid": str(uuid.uuid4())},
        {"sub": str(uuid.uuid4())},
    ],
)
def test_bad_access_tokens_are_refused(
    make_account: Callable[..., Account], changes: dict[str, Any]
) -> None:
    account = make_account()
    account.token = _forge(account, **changes)
    assert account.call("GET", "/auth/me").status_code == 401


def test_password_reset(make_account: Callable[..., Account], mailbox: Mailbox) -> None:
    account = make_account(ADDRESS)
    client = account.client
    count = len(mailbox.messages)
    unknown = client.post("/api/v1/auth/forgot-password", json={"email": "no@example.com"})
    assert len(mailbox.messages) == count
    known = client.post("/api/v1/auth/forgot-password", json={"email": ADDRESS})
    assert (unknown.status_code, unknown.json()) == (known.status_code, known.json())

    superseded = mailbox.last_token(ADDRESS)
    client.post("/api/v1/auth/forgot-password", json={"email": ADDRESS})
    token = mailbox.last_token(ADDRESS)
    new = "Entirely-New-Phrase-77"
    url = "/api/v1/auth/reset-password"
    assert client.post(url, json={"token": superseded, "password": new}).status_code == 400
    assert (
        client.post("/api/v1/auth/verify-email", json={"token": token}).status_code == 400
    )  # a token works only for its own purpose
    assert client.post(url, json={"token": token, "password": new}).status_code == 200
    assert client.post(url, json={"token": token, "password": new}).status_code == 400
    assert account.call("GET", "/auth/me").status_code == 401  # old sessions end
    assert login(client, ADDRESS, PASSWORD).status_code == 401
    assert login(client, ADDRESS, new).status_code == 200


def test_expired_reset_token(
    make_account: Callable[..., Account], mailbox: Mailbox, owner_engine: Engine
) -> None:
    client = make_account(ADDRESS).client
    client.post("/api/v1/auth/forgot-password", json={"email": ADDRESS})
    with owner_engine.begin() as conn:
        conn.execute(text("UPDATE user_tokens SET expires_at = now() - interval '1 second'"))
    body = {"token": mailbox.last_token(ADDRESS), "password": "Entirely-New-Phrase-77"}
    assert client.post("/api/v1/auth/reset-password", json=body).status_code == 400


def test_change_password_ends_other_sessions(
    make_account: Callable[..., Account], new_client: Callable[[], TestClient]
) -> None:
    account = make_account(ADDRESS)
    other = Account(
        new_client(), ADDRESS, login(new_client(), ADDRESS).json()["access_token"], account.org_id
    )
    body = {"current_password": "Wrong-Password-123", "new_password": "Entirely-New-Phrase-77"}
    assert account.call("POST", "/auth/change-password", json=body).status_code == 400
    body["current_password"] = PASSWORD
    assert account.call("POST", "/auth/change-password", json=body).status_code == 204
    assert account.call("GET", "/auth/me").status_code == 200
    assert other.call("GET", "/auth/me").status_code == 401


def test_sessions_belong_to_their_user(make_account: Callable[..., Account]) -> None:
    a, b = make_account(), make_account()
    session = a.call("GET", "/auth/sessions").json()[0]
    assert session["is_current"] is True
    assert b.call("DELETE", f"/auth/sessions/{session['id']}").status_code == 404
    assert a.call("DELETE", f"/auth/sessions/{session['id']}").status_code == 204
    assert a.call("GET", "/auth/me").status_code == 401


def test_disabled_user_is_locked_out(
    make_account: Callable[..., Account], owner_engine: Engine
) -> None:
    account = make_account(ADDRESS)
    with owner_engine.begin() as conn:
        conn.execute(text("UPDATE users SET disabled_at = now()"))
    assert account.call("GET", "/auth/me").status_code == 401
    assert account.client.post("/api/v1/auth/refresh").status_code == 401
    assert login(account.client, ADDRESS).status_code == 401


def test_purge_removes_only_what_expired(
    make_account: Callable[..., Account], owner_engine: Engine
) -> None:
    old, live = make_account(), make_account()
    with owner_engine.begin() as conn:
        conn.execute(
            text(
                "UPDATE user_sessions SET revoked_at = now() - interval '31 days' WHERE user_id ="
                " (SELECT id FROM users WHERE email = :e)"
            ),
            {"e": old.email},
        )
    assert purge_expired_credentials()["sessions"] == 1
    assert live.call("GET", "/auth/me").status_code == 200
