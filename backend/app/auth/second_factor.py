"""The second step of signing in: codes of an authenticator app (RFC 6238) and recovery codes."""

import base64
import hashlib
import hmac
import secrets
import struct
import uuid
from datetime import UTC, datetime
from urllib.parse import quote, urlencode

from fastapi import APIRouter, BackgroundTasks, Request
from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit import service as audit
from app.auth.deps import CurrentUser, DbSession, SignedIn
from app.auth.models import RecoveryCode, SecondFactor, User, UserSession
from app.auth.schemas import (
    CodeIn,
    PasswordAndCodeIn,
    PasswordIn,
    RecoveryCodesOut,
    SecondFactorOut,
    SecondFactorSetupOut,
)
from app.auth.service import revoke_sessions
from app.core.errors import ApiError
from app.core.ratelimit import Limit, enforce, reset
from app.core.security import decrypt, encrypt, hash_token, verify_password
from app.notifications.queue import enqueue_security_email

router = APIRouter(prefix="/auth/second-factor", tags=["auth"])

PERIOD = 30
DIGITS = 6
RECOVERY_CODES = 10
# Whoever tries codes knows the password already, so this is far stricter than the limit for that.
CODES_PER_USER = Limit("second-factor", 10, 3600)
PASSWORDS_PER_USER = Limit("second-factor-password", 10, 900)


def code_at(secret: str, step: int) -> str:
    # The standard uses SHA-1 here, and many apps know nothing else. It is safe within HMAC.
    digest = hmac.new(base64.b32decode(secret), struct.pack(">Q", step), hashlib.sha1).digest()
    offset = digest[-1] & 15
    number = struct.unpack(">I", digest[offset : offset + 4])[0] & 0x7FFFFFFF
    return str(number % 10**DIGITS).zfill(DIGITS)


def _step_of(secret: str, code: str, now: datetime) -> int | None:
    """The period a code belongs to. Clocks may differ by one period."""
    current = int(now.timestamp()) // PERIOD
    matching = [
        step
        for step in (current - 1, current, current + 1)
        if hmac.compare_digest(code_at(secret, step).encode(), code.encode())
    ]
    return matching[-1] if matching else None


async def is_on(db: AsyncSession, user_id: uuid.UUID) -> bool:
    return (
        await db.scalar(
            select(SecondFactor.user_id).where(
                SecondFactor.user_id == user_id, SecondFactor.confirmed_at.is_not(None)
            )
        )
        is not None
    )


async def _spend_app_code(
    db: AsyncSession, user_id: uuid.UUID, code: str, *, confirmed: bool
) -> bool:
    factor = await db.get(SecondFactor, user_id)
    if factor is None or (factor.confirmed_at is not None) != confirmed:
        return False
    step = _step_of(decrypt(factor.secret_encrypted), code.replace(" ", ""), datetime.now(UTC))
    if step is None:
        return False
    # One UPDATE both checks and spends the code, so it cannot be used twice in parallel.
    spent = await db.scalar(
        update(SecondFactor)
        .where(SecondFactor.user_id == user_id, SecondFactor.last_step < step)
        .values(last_step=step)
        .returning(SecondFactor.user_id)
    )
    return spent is not None


async def _spend_recovery_code(db: AsyncSession, user_id: uuid.UUID, code: str) -> bool:
    spent = await db.scalar(
        update(RecoveryCode)
        .where(
            RecoveryCode.user_id == user_id,
            RecoveryCode.code_hash == hash_token(_plain(code)),
            RecoveryCode.used_at.is_(None),
        )
        .values(used_at=datetime.now(UTC))
        .returning(RecoveryCode.id)
    )
    return spent is not None


def _plain(code: str) -> str:
    return code.replace("-", "").replace(" ", "").lower()


async def check(db: AsyncSession, request: Request, user: User, code: str) -> None:
    """Accept a code of the app or a recovery code once, or fail."""
    await enforce(CODES_PER_USER, str(user.id))
    if not await _spend_app_code(db, user.id, code, confirmed=True):
        if not await _spend_recovery_code(db, user.id, code):
            audit.record(db, request, "auth.second_factor_failed", actor_id=user.id)
            await db.commit()  # keep the audit row although the request fails
            raise _wrong_code()
        audit.record(db, request, "auth.recovery_code_used", actor_id=user.id)
        await enqueue_security_email("recovery_code_used", user.email)
    await reset(CODES_PER_USER, str(user.id))


def _wrong_code() -> ApiError:
    return ApiError(
        400,
        "invalid_code",
        "This code is not correct, or it was used already. Wait for the next one in your app.",
    )


async def _check_password(current: CurrentUser, password: str) -> None:
    await enforce(PASSWORDS_PER_USER, str(current.user.id))
    if not await verify_password(current.user.password_hash, password):
        raise ApiError(400, "invalid_password", "The password is not correct.")


async def _new_recovery_codes(db: AsyncSession, user_id: uuid.UUID) -> RecoveryCodesOut:
    await db.execute(delete(RecoveryCode).where(RecoveryCode.user_id == user_id))
    codes = []
    for _ in range(RECOVERY_CODES):
        # 80 random bits, so a fast digest is enough.
        plain = base64.b32encode(secrets.token_bytes(10)).decode().lower()
        db.add(RecoveryCode(user_id=user_id, code_hash=hash_token(plain)))
        codes.append("-".join(plain[i : i + 4] for i in range(0, 16, 4)))
    return RecoveryCodesOut(recovery_codes=codes)


@router.get("")
async def get_second_factor(db: DbSession, current: SignedIn) -> SecondFactorOut:
    factor = await db.get(SecondFactor, current.user.id)
    left = await db.scalar(
        select(func.count()).where(
            RecoveryCode.user_id == current.user.id, RecoveryCode.used_at.is_(None)
        )
    )
    return SecondFactorOut(
        enabled_at=factor.confirmed_at if factor else None, recovery_codes_left=left or 0
    )


@router.post("/setup")
async def set_up(body: PasswordIn, db: DbSession, current: SignedIn) -> SecondFactorSetupOut:
    """Make a key for the app. Nothing changes until a code from the app confirms it."""
    await _check_password(current, body.password)
    if await is_on(db, current.user.id):
        raise ApiError(409, "already_on", "The second step is on already.")
    await db.execute(delete(SecondFactor).where(SecondFactor.user_id == current.user.id))
    secret = base64.b32encode(secrets.token_bytes(20)).decode()
    db.add(SecondFactor(user_id=current.user.id, secret_encrypted=encrypt(secret)))
    label = quote(f"WorkPulse AI:{current.user.email}")
    query = urlencode({"secret": secret, "issuer": "WorkPulse AI"}, quote_via=quote)
    return SecondFactorSetupOut(secret=secret, address=f"otpauth://totp/{label}?{query}")


@router.post("/confirm")
async def confirm(
    body: CodeIn, request: Request, tasks: BackgroundTasks, db: DbSession, current: SignedIn
) -> RecoveryCodesOut:
    """Turn it on. Other sessions end, because they were opened with the password alone."""
    await enforce(CODES_PER_USER, str(current.user.id))
    if not await _spend_app_code(db, current.user.id, body.code, confirmed=False):
        raise _wrong_code()
    now = datetime.now(UTC)
    await db.execute(
        update(SecondFactor).where(SecondFactor.user_id == current.user.id).values(confirmed_at=now)
    )
    await db.execute(
        update(UserSession).where(UserSession.id == current.session_id).values(second_factor_at=now)
    )
    await revoke_sessions(db, current.user.id, "second_factor_on", keep=current.session_id)
    audit.record(db, request, "auth.second_factor_on", actor_id=current.user.id)
    tasks.add_task(enqueue_security_email, "second_factor_on", current.user.email)
    return await _new_recovery_codes(db, current.user.id)


@router.post("/recovery-codes")
async def renew_recovery_codes(
    body: PasswordAndCodeIn, request: Request, db: DbSession, current: SignedIn
) -> RecoveryCodesOut:
    """Make new recovery codes. The old ones stop working."""
    await _check_password(current, body.password)
    await check(db, request, current.user, body.code)
    audit.record(db, request, "auth.recovery_codes_renewed", actor_id=current.user.id)
    return await _new_recovery_codes(db, current.user.id)


@router.post("/turn-off", status_code=204)
async def turn_off(
    body: PasswordAndCodeIn,
    request: Request,
    tasks: BackgroundTasks,
    db: DbSession,
    current: SignedIn,
) -> None:
    await _check_password(current, body.password)
    await check(db, request, current.user, body.code)
    await db.execute(delete(SecondFactor).where(SecondFactor.user_id == current.user.id))
    await db.execute(delete(RecoveryCode).where(RecoveryCode.user_id == current.user.id))
    await db.execute(
        update(UserSession)
        .where(UserSession.user_id == current.user.id)
        .values(second_factor_at=None)
    )
    audit.record(db, request, "auth.second_factor_off", actor_id=current.user.id)
    tasks.add_task(enqueue_security_email, "second_factor_off", current.user.email)
