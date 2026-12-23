from collections.abc import Callable
from typing import Any

import pytest
from alembic import command
from alembic.config import Config
from pydantic import ValidationError
from redis.exceptions import ConnectionError as RedisConnectionError
from sqlalchemy import Engine, text

from app.core.config import Settings
from app.core.logging import redact
from tests.conftest import Account


def test_health_and_security_headers(client: Any) -> None:
    assert client.get("/health/live").json() == {"status": "ok"}
    ready = client.get("/health/ready")
    assert ready.status_code == 200
    assert ready.json() == {"status": "ok", "database": "ok", "redis": "ok"}
    assert ready.headers["x-content-type-options"] == "nosniff"
    assert "default-src 'none'" in ready.headers["content-security-policy"]
    assert len(ready.headers["x-request-id"]) == 32


def test_readiness_reports_a_dead_dependency(client: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    async def down() -> None:
        raise RedisConnectionError("down")

    monkeypatch.setattr("app.health.router._redis", down)
    response = client.get("/health/ready")
    assert response.status_code == 503
    assert response.json()["redis"] == "unavailable"
    assert response.json()["database"] == "ok"


def test_metrics_use_route_templates(client: Any) -> None:
    client.get("/api/v1/organizations/0f0f0f0f-0000-0000-0000-000000000000")
    body = client.get("/metrics").text
    assert 'route="/organizations/{organization_id}"' in body
    assert "0f0f0f0f" not in body


def test_errors_share_one_shape_and_never_echo_input(client: Any) -> None:
    missing = client.get("/api/v1/nope")
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "not_found"
    invalid = client.post("/api/v1/auth/login", json={"email": "nope", "password": "sekret-value"})
    assert invalid.status_code == 422
    assert invalid.json()["error"]["details"][0]["field"] == "email"
    assert "sekret-value" not in invalid.text


def test_untrusted_request_id_is_replaced(client: Any) -> None:
    response = client.get("/health/live", headers={"X-Request-ID": 'x" injected'})
    assert "injected" not in response.headers["x-request-id"]


def test_log_redaction() -> None:
    event = redact(None, "info", {"access_token": "abc", "Password": "x", "route": "/a"})
    assert event == {"access_token": "[redacted]", "Password": "[redacted]", "route": "/a"}


@pytest.mark.parametrize(
    "override",
    [
        {"public_web_url": "http://app.example.com"},
        {"jwt_secret": "change-me-change-me-change-me-change-me"},
        {"smtp_starttls": False},
        {"cors_origins": ["*"]},
        {"jwt_secret": "short"},
        {"s3_public_url": "http://files.example.com"},
        {"agent_url": "http://agents.example.com"},
        {"s3_agent_url": "http://files.example.com"},
        {"s3_secret_key": None},
        {"encryption_key": None},
        {"encryption_key": "short"},
    ],
)
def test_production_refuses_unsafe_settings(override: dict[str, Any]) -> None:
    safe: dict[str, Any] = {
        "environment": "production",
        "public_web_url": "https://app.example.com",
        "jwt_secret": "k" * 40,
        "encryption_key": "e" * 40,
        "smtp_starttls": True,
        "s3_public_url": "https://files.example.com",
        "s3_access_key": "access",
        "s3_secret_key": "secret",
    }
    Settings(**safe)
    with pytest.raises(ValidationError):
        Settings(**{**safe, **override})


def test_migrations_match_models_and_reverse(owner_engine: Engine) -> None:
    config = Config("alembic.ini")
    command.check(config)
    command.downgrade(config, "base")
    with owner_engine.connect() as conn:
        left = conn.scalar(text("SELECT count(*) FROM pg_tables WHERE schemaname = 'public'"))
    command.upgrade(config, "head")
    assert left == 1  # only alembic_version


@pytest.mark.parametrize(
    "path", ["/employees?search=%00", "/attendance?day=2026-01-05&search=a%00b"]
)
def test_a_null_character_is_a_wrong_request_and_no_fault(
    make_account: Callable[..., Account], path: str
) -> None:
    refused = make_account().call("GET", path)
    assert (refused.status_code, refused.json()["error"]["code"]) == (422, "invalid_value")


def test_a_null_character_in_stored_text(make_account: Callable[..., Account]) -> None:
    refused = make_account().call("POST", "/departments", json={"name": "a\x00b"})
    assert refused.status_code == 422
