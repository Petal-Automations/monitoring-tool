"""Session, refresh-token and single-use token logic."""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session

from app.auth.models import RefreshToken, TokenPurpose, User, UserSession, UserToken
from app.core.config import get_settings
from app.core.errors import ApiError
from app.core.security import hash_token, new_opaque_token, next_refresh_token

REPEAT_WINDOW = timedelta(seconds=30)


@dataclass(frozen=True)
class IssuedSession:
    user_id: uuid.UUID
    session_id: uuid.UUID
    refresh_token: str
    refresh_expires_at: datetime


class RefreshRejected(Exception):
    def __init__(self, reused_session: UserSession | None = None) -> None:
        super().__init__("refresh rejected")
        self.reused_session = reused_session


async def start_session(
    db: AsyncSession,
    user: User,
    ip: str | None,
    user_agent: str | None,
    *,
    second_factor: bool = False,
) -> IssuedSession:
    now = datetime.now(UTC)
    session = UserSession(
        id=uuid.uuid4(),
        user_id=user.id,
        ip_address=ip,
        user_agent=(user_agent or "")[:400] or None,
        last_seen_at=now,
        expires_at=now + timedelta(days=get_settings().session_max_days),
        second_factor_at=now if second_factor else None,
    )
    db.add(session)
    await db.flush()
    return _issue(db, session, new_opaque_token()[0], now)


def _issue(db: AsyncSession, session: UserSession, token: str, now: datetime) -> IssuedSession:
    expires = min(now + timedelta(days=get_settings().refresh_token_days), session.expires_at)
    db.add(RefreshToken(session_id=session.id, token_hash=hash_token(token), expires_at=expires))
    return IssuedSession(session.user_id, session.id, token, expires)


async def rotate(db: AsyncSession, token: str) -> IssuedSession:
    """Exchange a refresh token for its successor.

    A spent token normally means that two parties hold the same chain, so the session is revoked.
    One case is harmless and common: a page reload drops the response, and the browser repeats the
    exchange with the old cookie. That repeat is answered with the same successor, but only for a
    short time and only while nobody has used the successor.
    """
    now = datetime.now(UTC)
    current = await db.scalar(
        select(RefreshToken).where(RefreshToken.token_hash == hash_token(token)).with_for_update()
    )
    if current is None:
        raise RefreshRejected
    session = await db.get_one(UserSession, current.session_id, with_for_update=True)
    if session.revoked_at is not None or session.expires_at <= now:
        raise RefreshRejected
    user = await db.get_one(User, session.user_id)
    if user.disabled_at is not None:
        raise RefreshRejected

    following = next_refresh_token(token)
    if current.used_at is not None:
        successor = await db.scalar(
            select(RefreshToken).where(
                RefreshToken.token_hash == hash_token(following),
                RefreshToken.used_at.is_(None),
            )
        )
        if successor is None or current.used_at < now - REPEAT_WINDOW:
            session.revoked_at = now
            session.revoked_reason = "refresh_reuse"
            raise RefreshRejected(session)
        return IssuedSession(session.user_id, session.id, following, successor.expires_at)

    if current.expires_at <= now:
        raise RefreshRejected
    current.used_at = now
    session.last_seen_at = now
    return _issue(db, session, following, now)


async def revoke_sessions(
    db: AsyncSession, user_id: uuid.UUID, reason: str, *, keep: uuid.UUID | None = None
) -> None:
    query = update(UserSession).where(
        UserSession.user_id == user_id, UserSession.revoked_at.is_(None)
    )
    if keep is not None:
        query = query.where(UserSession.id != keep)
    await db.execute(query.values(revoked_at=datetime.now(UTC), revoked_reason=reason))


def create_user_token(
    db: Session, user_id: uuid.UUID, purpose: TokenPurpose, lifetime: timedelta
) -> str:
    """Create a single-use token and cancel earlier unused ones. Runs in the worker."""
    now = datetime.now(UTC)
    db.execute(
        update(UserToken)
        .where(
            UserToken.user_id == user_id,
            UserToken.purpose == purpose,
            UserToken.used_at.is_(None),
        )
        .values(used_at=now)
    )
    token, digest = new_opaque_token()
    db.add(
        UserToken(user_id=user_id, purpose=purpose, token_hash=digest, expires_at=now + lifetime)
    )
    return token


async def consume_user_token(db: AsyncSession, token: str, purpose: TokenPurpose) -> User:
    now = datetime.now(UTC)
    # One UPDATE both checks and spends the token, so it cannot be used twice in parallel.
    user_id = await db.scalar(
        update(UserToken)
        .where(
            UserToken.token_hash == hash_token(token),
            UserToken.purpose == purpose,
            UserToken.used_at.is_(None),
            UserToken.expires_at > now,
        )
        .values(used_at=now)
        .returning(UserToken.user_id)
    )
    user = await db.get(User, user_id, with_for_update=True) if user_id else None
    if user is None or user.disabled_at is not None:
        raise ApiError(400, "invalid_token", "This link is invalid or has expired.")
    return user
