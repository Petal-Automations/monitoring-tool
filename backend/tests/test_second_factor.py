import re
import time
from typing import Any

import pytest
from sqlalchemy import Engine, text

from app.admin import cli
from app.auth.second_factor import code_at
from app.core.config import get_settings
from app.core.security import decrypt, encrypt
from tests.conftest import PASSWORD, Account, Mailbox
from tests.test_tenancy import MakeAccount

FACTOR = "/auth/second-factor"


def _step(offset: int = 0) -> int:
    return int(time.time()) // 30 + offset


def set_up(account: Account) -> str:
    answer = account.call("POST", f"{FACTOR}/setup", json={"password": PASSWORD})
    assert answer.status_code == 200, answer.text
    secret = answer.json()["secret"]
    assert f"secret={secret}" in answer.json()["address"]
    return str(secret)


def turn_on(account: Account) -> tuple[str, list[str]]:
    """Uses up the code of now. Tests that need another one take that of the next period."""
    secret = set_up(account)
    answer = account.call("POST", f"{FACTOR}/confirm", json={"code": code_at(secret, _step())})
    assert answer.status_code == 200, answer.text
    return secret, answer.json()["recovery_codes"]


def sign_in(account: Account, code: str | None = None, password: str = PASSWORD) -> Any:
    body = {"email": account.email, "password": password, "code": code}
    return account.client.post("/api/v1/auth/login", json=body)


def error(answer: Any) -> tuple[int, str]:
    return answer.status_code, answer.json()["error"]["code"]


@pytest.mark.parametrize(
    ("moment", "code"),
    [(59, "287082"), (1111111109, "081804"), (1234567890, "005924"), (20000000000, "353130")],
)
def test_codes_are_those_of_the_standard(moment: int, code: str) -> None:
    """The examples of RFC 6238, appendix B, shortened to six digits."""
    assert code_at("GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ", moment // 30) == code


def test_signing_in_needs_the_code_once_it_is_on(make_account: MakeAccount) -> None:
    account = make_account()
    secret = set_up(account)
    # Not confirmed yet, so nothing changed.
    assert sign_in(account).status_code == 200
    assert account.call("GET", FACTOR).json() == {"enabled_at": None, "recovery_codes_left": 0}
    assert account.call("GET", "/auth/me").json()["second_factor"] is False

    first = code_at(secret, _step())
    assert account.call("POST", f"{FACTOR}/confirm", json={"code": first}).status_code == 200
    assert account.call("GET", "/auth/me").json()["second_factor"] is True
    assert account.call("GET", FACTOR).json()["recovery_codes_left"] == 10
    assert error(account.call("POST", f"{FACTOR}/setup", json={"password": PASSWORD})) == (
        409,
        "already_on",
    )

    assert error(sign_in(account)) == (401, "second_factor_needed")
    # A wrong password does not reveal that there is a second step.
    assert error(sign_in(account, password="not the password")) == (401, "invalid_credentials")
    assert error(sign_in(account, first)) == (400, "invalid_code")  # used already
    following = code_at(secret, _step(1))
    answer = sign_in(account, f"{following[:3]} {following[3:]}")
    assert answer.status_code == 200
    bearer = {"Authorization": f"Bearer {answer.json()['access_token']}"}
    assert account.client.get("/api/v1/auth/me", headers=bearer).json()["second_factor"] is True
    assert error(sign_in(account, following)) == (400, "invalid_code")


def test_turning_it_on_ends_sessions_with_the_password_alone(make_account: MakeAccount) -> None:
    account = make_account()
    other = sign_in(account).json()["access_token"]
    turn_on(account)
    bearer = {"Authorization": f"Bearer {other}"}
    assert account.client.get("/api/v1/auth/me", headers=bearer).status_code == 401
    assert account.call("GET", "/auth/me").status_code == 200


def test_a_recovery_code_works_once(make_account: MakeAccount, mailbox: Mailbox) -> None:
    account = make_account()
    secret, codes = turn_on(account)
    assert len(set(codes)) == 10
    assert all(re.fullmatch(r"([a-z2-7]{4}-){3}[a-z2-7]{4}", code) for code in codes)
    assert sign_in(account, codes[0].upper()).status_code == 200
    assert error(sign_in(account, codes[0])) == (400, "invalid_code")
    assert account.call("GET", FACTOR).json()["recovery_codes_left"] == 9
    subjects = [subject for to, subject, _ in mailbox.messages if to == account.email]
    assert {"A recovery code was used", "Sign-in now needs a second step"} <= set(subjects)

    renewed = account.call(
        "POST",
        f"{FACTOR}/recovery-codes",
        json={"password": PASSWORD, "code": code_at(secret, _step(1))},
    )
    assert renewed.status_code == 200
    assert error(sign_in(account, codes[1])) == (400, "invalid_code")
    assert sign_in(account, renewed.json()["recovery_codes"][1]).status_code == 200


def test_codes_of_someone_else_do_not_work(make_account: MakeAccount) -> None:
    account, other = make_account(), make_account()
    turn_on(account)
    secret, codes = turn_on(other)
    assert error(sign_in(account, codes[0])) == (400, "invalid_code")
    assert error(sign_in(account, code_at(secret, _step(1)))) == (400, "invalid_code")
    assert sign_in(other, codes[0]).status_code == 200


def test_changes_need_the_password_and_a_code(make_account: MakeAccount) -> None:
    account = make_account()
    wrong = {"password": "not the password", "code": "000000"}
    assert error(account.call("POST", f"{FACTOR}/setup", json=wrong)) == (400, "invalid_password")
    secret, _ = turn_on(account)
    for path in ("turn-off", "recovery-codes"):
        answer = account.call("POST", f"{FACTOR}/{path}", json=wrong)
        assert error(answer) == (400, "invalid_password")
        answer = account.call("POST", f"{FACTOR}/{path}", json={**wrong, "password": PASSWORD})
        assert error(answer) == (400, "invalid_code")
    given = {"password": PASSWORD, "code": code_at(secret, _step(1))}
    assert account.call("POST", f"{FACTOR}/turn-off", json=given).status_code == 204
    assert account.call("GET", "/auth/me").json()["second_factor"] is False
    assert sign_in(account).status_code == 200


def test_guessing_codes_stops_soon(make_account: MakeAccount) -> None:
    account = make_account()
    secret, _ = turn_on(account)
    answers = [error(sign_in(account, "000000"))[0] for _ in range(11)]
    assert answers[:9] == [400] * 9
    assert answers[-1] == 429
    # The right code does not help any more either.
    assert sign_in(account, code_at(secret, _step(1))).status_code == 429


def test_nothing_readable_is_stored(make_account: MakeAccount, owner_engine: Engine) -> None:
    account = make_account()
    secret, codes = turn_on(account)
    with owner_engine.connect() as conn:
        stored = str(conn.execute(text("SELECT * FROM second_factors")).all())
        stored += str(conn.execute(text("SELECT * FROM recovery_codes")).all())
        stored += str(conn.execute(text("SELECT * FROM audit_logs")).all())
    assert secret not in stored
    assert not any(code in stored or code.replace("-", "") in stored for code in codes)


def test_the_encryption_key_can_be_changed(monkeypatch: pytest.MonkeyPatch) -> None:
    class Key(str):
        def get_secret_value(self) -> str:
            return str(self)

    settings = get_settings()
    monkeypatch.setattr(settings, "encryption_key", Key("a" * 32))
    old = encrypt("something")
    monkeypatch.setattr(settings, "encryption_previous_key", Key("a" * 32))
    monkeypatch.setattr(settings, "encryption_key", Key("b" * 32))
    assert decrypt(old) == "something"
    monkeypatch.setattr(settings, "encryption_previous_key", None)
    with pytest.raises(RuntimeError, match="encryption key"):
        decrypt(old)


def test_staff_needs_it(make_account: MakeAccount, monkeypatch: pytest.MonkeyPatch) -> None:
    from tests.test_platform import _Url

    account = make_account()
    monkeypatch.setattr(get_settings(), "migration_database_url", _Url())
    assert cli.main(["add", account.email]) == 0
    assert error(account.call("GET", "/admin/overview")) == (403, "second_factor_required")
    turn_on(account)
    assert account.call("GET", "/admin/overview").status_code == 200

    # Lost phone and lost codes: whoever controls the server turns it off, and every session ends.
    assert cli.main(["reset-second-factor", account.email]) == 0
    assert account.call("GET", "/auth/me").status_code == 401
    answer = sign_in(account)
    bearer = {"Authorization": f"Bearer {answer.json()['access_token']}"}
    assert error(account.client.get("/api/v1/admin/overview", headers=bearer)) == (
        403,
        "second_factor_required",
    )
