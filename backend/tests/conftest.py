"""Tests run against a real PostgreSQL and Redis, as the same unprivileged role as production."""

import os
import re
import uuid
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from typing import Any

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from redis import Redis
from sqlalchemy import Engine, create_engine, text

if "test" not in os.environ.get("WP_MIGRATION_DATABASE_URL", ""):
    pytest.exit("Set WP_MIGRATION_DATABASE_URL to a database whose name contains 'test'", 2)

from app.main import app
from app.models import Base
from app.notifications import email
from app.worker.celery_app import celery_app

celery_app.loader.import_default_modules()

PASSWORD = "Correct-Horse-Battery-9"


@pytest.fixture(scope="session")
def owner_engine() -> Iterator[Engine]:
    """Owning role. Used only to migrate, clean up and inspect."""
    engine = create_engine(os.environ["WP_MIGRATION_DATABASE_URL"])
    command.upgrade(Config("alembic.ini"), "head")
    yield engine
    engine.dispose()


@pytest.fixture(scope="session")
def app_engine(owner_engine: Engine) -> Iterator[Engine]:
    engine = create_engine(os.environ["WP_DATABASE_URL"])
    yield engine
    engine.dispose()


@pytest.fixture(scope="session")
def running_app(owner_engine: Engine) -> Iterator[TestClient]:
    with TestClient(app) as client:
        yield client


@pytest.fixture(autouse=True)
def clean_state(owner_engine: Engine) -> None:
    # The price list comes from a migration and stays.
    keep = {"subscription_plans", "plan_prices"}
    tables = ", ".join(t.name for t in Base.metadata.sorted_tables if t.name not in keep)
    with owner_engine.begin() as conn:
        conn.execute(text(f"TRUNCATE {tables} CASCADE"))
    with Redis.from_url(os.environ["WP_REDIS_URL"]) as redis:
        redis.flushdb()


@dataclass
class Mailbox:
    messages: list[tuple[str, str, str]] = field(default_factory=list)

    def last_token(self, address: str) -> str:
        body = next(b for to, _, b in reversed(self.messages) if to == address)
        match = re.search(r"#token=(\S+)", body)
        assert match
        return match.group(1)


@pytest.fixture(autouse=True)
def mailbox(monkeypatch: pytest.MonkeyPatch) -> Mailbox:
    """Run queued jobs at once through the real task, and catch mail at the SMTP boundary."""
    box = Mailbox()
    monkeypatch.setattr(email, "deliver", lambda *message: box.messages.append(message))

    def run_now(name: str, args: list[Any], **_: Any) -> None:
        celery_app.tasks[name].apply(args=args).get()  # Also tries again, without the wait.

    monkeypatch.setattr(celery_app, "send_task", run_now)
    return box


@pytest.fixture
def new_client(running_app: TestClient) -> Callable[[], TestClient]:
    """Separate cookie jars over the one running application."""

    def make() -> TestClient:
        client = TestClient(app, raise_server_exceptions=False)
        client.portal = running_app.portal
        return client

    return make


@pytest.fixture
def client(new_client: Callable[[], TestClient]) -> TestClient:
    return new_client()


@dataclass
class Account:
    client: TestClient
    email: str
    token: str
    org_id: str

    @property
    def auth(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.token}"}

    @property
    def headers(self) -> dict[str, str]:
        return {**self.auth, "X-Organization-ID": self.org_id}

    def call(self, method: str, path: str, **kwargs: Any) -> Any:
        headers = {**self.headers, **kwargs.pop("headers", {})}
        return self.client.request(method, f"/api/v1{path}", headers=headers, **kwargs)


def register(client: TestClient, address: str, org: str = "Acme Works") -> Any:
    return client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Test Person",
            "email": address,
            "password": PASSWORD,
            "organization_name": org,
        },
    )


def login(client: TestClient, address: str, password: str = PASSWORD) -> Any:
    return client.post("/api/v1/auth/login", json={"email": address, "password": password})


@pytest.fixture
def make_account(new_client: Callable[[], TestClient], mailbox: Mailbox) -> Callable[..., Account]:
    def make(address: str | None = None, org: str = "Acme Works") -> Account:
        address = address or f"u{uuid.uuid4().hex[:10]}@example.com"
        client = new_client()
        assert register(client, address, org).status_code == 202
        token = mailbox.last_token(address)
        assert client.post("/api/v1/auth/verify-email", json={"token": token}).status_code == 200
        access = login(client, address).json()["access_token"]
        me = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {access}"}).json()
        return Account(client, address, access, me["memberships"][0]["organization_id"])

    return make


@pytest.fixture
def add_member(owner_engine: Engine) -> Callable[..., str]:
    """Put an account in another account's organization, without an invitation."""

    def add(org_id: str, address: str, role_key: str) -> str:
        with owner_engine.begin() as conn:
            return str(
                conn.execute(
                    text(
                        "INSERT INTO organization_memberships"
                        " (id, organization_id, user_id, role_id)"
                        " SELECT gen_random_uuid(), r.organization_id, u.id, r.id"
                        " FROM roles r, users u WHERE r.organization_id = :org AND r.key = :role"
                        " AND u.email = :email RETURNING id"
                    ),
                    {"org": org_id, "role": role_key, "email": address},
                ).scalar_one()
            )

    return add
