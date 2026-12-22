"""Password hashing, opaque tokens and access tokens."""

import base64
import hashlib
import hmac
import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from cryptography.fernet import Fernet, InvalidToken, MultiFernet
from starlette.concurrency import run_in_threadpool

from app.core.config import get_settings

_ALGORITHM = "HS256"
_ISSUER = "workpulse"
_AUDIENCE = "workpulse-api"
_hasher = PasswordHasher()  # Argon2id with the library's current recommended parameters
# Verified when an account does not exist, so that response time does not reveal it.
_DUMMY_HASH = _hasher.hash(secrets.token_urlsafe(16))


async def hash_password(password: str) -> str:
    return await run_in_threadpool(_hasher.hash, password)


def _verify(password_hash: str, password: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except (VerificationError, InvalidHashError):
        return False


async def verify_password(password_hash: str | None, password: str) -> bool:
    matches = await run_in_threadpool(_verify, password_hash or _DUMMY_HASH, password)
    return matches and password_hash is not None


def needs_rehash(password_hash: str) -> bool:
    return _hasher.check_needs_rehash(password_hash)


def new_opaque_token() -> tuple[str, str]:
    """Return a random token and the digest to store. The token itself is never stored."""
    token = secrets.token_urlsafe(32)
    return token, hash_token(token)


def hash_token(token: str) -> str:
    # The token has 256 bits of entropy, so a fast digest is enough.
    return hashlib.sha256(token.encode()).hexdigest()


def new_tenant_token(org_id: uuid.UUID) -> tuple[str, str]:
    """Like ``new_opaque_token``, for a token that names its organization.

    The lookup can then run under that tenant's row-level security and needs no exception from it.
    A forged organization finds nothing, because the digest covers the whole token.
    """
    token = f"{org_id}.{new_opaque_token()[0]}"
    return token, hash_token(token)


def tenant_of_token(token: str) -> uuid.UUID | None:
    try:
        return uuid.UUID(token.partition(".")[0])
    except ValueError:
        return None


def next_refresh_token(token: str) -> str:
    """Derive the successor of a refresh token.

    Because the result depends only on the old token and a server key, a client that lost the
    response can repeat the exchange and get the same successor, not a second chain.
    """
    key = get_settings().jwt_secret.get_secret_value().encode()
    digest = hmac.new(key, b"refresh-successor|" + token.encode(), hashlib.sha256).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode()


def _cipher() -> MultiFernet:
    s = get_settings()
    # Only development runs without a key of its own. The settings refuse that when deployed.
    keys = [s.encryption_key or s.jwt_secret, s.encryption_previous_key]
    return MultiFernet(
        [
            Fernet(
                base64.urlsafe_b64encode(hashlib.sha256(key.get_secret_value().encode()).digest())
            )
            for key in keys
            if key
        ]
    )


def encrypt(text: str) -> str:
    return _cipher().encrypt(text.encode()).decode()


def decrypt(stored: str) -> str:
    try:
        return _cipher().decrypt(stored.encode()).decode()
    except InvalidToken as exc:
        raise RuntimeError("the encryption key does not fit the stored data") from exc


@dataclass(frozen=True)
class AccessClaims:
    user_id: uuid.UUID
    session_id: uuid.UUID


def create_access_token(user_id: uuid.UUID, session_id: uuid.UUID) -> tuple[str, int]:
    s = get_settings()
    now = datetime.now(UTC)
    lifetime = timedelta(minutes=s.access_token_minutes)
    token = jwt.encode(
        {
            "iss": _ISSUER,
            "aud": _AUDIENCE,
            "sub": str(user_id),
            "sid": str(session_id),
            "iat": now,
            "exp": now + lifetime,
        },
        s.jwt_secret.get_secret_value(),
        algorithm=_ALGORITHM,
    )
    return token, int(lifetime.total_seconds())


def decode_access_token(token: str) -> AccessClaims | None:
    s = get_settings()
    for secret in (s.jwt_secret, s.jwt_previous_secret):
        if secret is None:
            continue
        try:
            claims = jwt.decode(
                token,
                secret.get_secret_value(),
                algorithms=[_ALGORITHM],
                audience=_AUDIENCE,
                issuer=_ISSUER,
                options={"require": ["exp", "sub", "sid", "aud", "iss"]},
            )
            return AccessClaims(uuid.UUID(claims["sub"]), uuid.UUID(claims["sid"]))
        except (jwt.PyJWTError, ValueError):
            continue
    return None
