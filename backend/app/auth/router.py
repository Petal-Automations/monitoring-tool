import uuid
from datetime import UTC, datetime
from typing import Annotated
from urllib.parse import urlsplit

from fastapi import APIRouter, BackgroundTasks, Cookie, Depends, Request, Response
from fastapi.responses import JSONResponse
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import joinedload

from app.admin.models import PlatformAdmin
from app.audit import service as audit
from app.auth import second_factor, service
from app.auth.deps import DbSession, SignedIn, open_support, support_role
from app.auth.models import TokenPurpose, User, UserSession
from app.auth.schemas import (
    AccessTokenOut,
    ChangePasswordIn,
    DeleteAccountIn,
    EmailIn,
    LoginIn,
    MembershipOut,
    MeOut,
    MessageOut,
    RegisterIn,
    ResetPasswordIn,
    SessionOut,
    TokenIn,
    UserOut,
)
from app.core.config import get_settings
from app.core.db import set_rls_context
from app.core.errors import ApiError, forbidden, not_found, unauthorized
from app.core.logging import get_logger
from app.core.ratelimit import Limit, enforce, reset
from app.core.security import (
    create_access_token,
    hash_password,
    needs_rehash,
    verify_password,
)
from app.employees.models import Employee
from app.notifications.queue import enqueue_account_email, enqueue_security_email
from app.organizations.models import Organization, OrganizationMembership
from app.organizations.service import create_organization

log = get_logger(__name__)
router = APIRouter(prefix="/auth", tags=["auth"])

REFRESH_COOKIE = "wp_refresh"
_COOKIE_PATH = "/api/v1/auth"

LOGIN_PER_IP = Limit("login-ip", 30, 60)
LOGIN_PER_ACCOUNT_AND_IP = Limit("login-account-ip", 10, 900)
LOGIN_PER_ACCOUNT = Limit("login-account", 50, 900)
REGISTER_PER_IP = Limit("register-ip", 10, 3600)
EMAIL_PER_IP = Limit("email-ip", 20, 3600)
EMAIL_PER_ACCOUNT = Limit("email-account", 5, 3600)
TOKEN_PER_IP = Limit("token-ip", 30, 900)
PASSWORD_CHANGE_PER_USER = Limit("password-change", 10, 900)

CHECK_INBOX = "Check your inbox. If the address can be used, we have sent a message to it."


def _ip(request: Request) -> str:
    return audit.client_ip(request) or "unknown"


async def require_trusted_origin(request: Request) -> None:
    """CSRF guard for the endpoints that act on the refresh cookie.

    The cookie is SameSite=Strict. This check also covers a hostile sibling subdomain, which the
    browser treats as the same site.
    """
    origin = request.headers.get("origin")
    if origin is None:
        return
    parts = urlsplit(origin)
    if f"{parts.scheme}://{parts.netloc}" not in get_settings().allowed_origins:
        raise forbidden("This request came from an untrusted origin.")


FromTrustedOrigin = Depends(require_trusted_origin)


def _session_response(issued: service.IssuedSession) -> JSONResponse:
    token, expires_in = create_access_token(issued.user_id, issued.session_id)
    body = AccessTokenOut(access_token=token, expires_in=expires_in)
    response = JSONResponse(body.model_dump())
    response.set_cookie(
        REFRESH_COOKIE,
        issued.refresh_token,
        expires=issued.refresh_expires_at,
        path=_COOKIE_PATH,
        secure=urlsplit(get_settings().public_web_url).scheme == "https",
        httponly=True,
        samesite="strict",
    )
    return response


def _clear_cookie(response: Response) -> None:
    response.delete_cookie(REFRESH_COOKIE, path=_COOKIE_PATH, httponly=True, samesite="strict")


@router.post("/register", status_code=202)
async def register(body: RegisterIn, request: Request, db: DbSession) -> MessageOut:
    """Create an account and its first organization.

    The answer is the same for a known address, so the endpoint does not reveal who has an account.
    """
    await enforce(REGISTER_PER_IP, _ip(request))
    password_hash = await hash_password(body.password)
    user = User(email=body.email, full_name=body.full_name, password_hash=password_hash)
    try:
        async with db.begin_nested():
            db.add(user)
    except IntegrityError:
        await enqueue_account_email("already_registered", body.email)
        return MessageOut(message=CHECK_INBOX)
    organization = await create_organization(db, user, body.organization_name, body.timezone)
    audit.record(
        db,
        request,
        "organization.created",
        actor_id=user.id,
        org_id=organization.id,
        target_type="organization",
        target_id=organization.id,
    )
    # The worker reads the user, so the account has to be committed before the job is queued.
    await db.commit()
    await enqueue_account_email("verify_email", body.email)
    return MessageOut(message=CHECK_INBOX)


@router.post("/resend-verification", status_code=202)
async def resend_verification(body: EmailIn, request: Request) -> MessageOut:
    await enforce(EMAIL_PER_IP, _ip(request))
    await enforce(EMAIL_PER_ACCOUNT, f"verify:{body.email}")
    await enqueue_account_email("verify_email", body.email)
    return MessageOut(message=CHECK_INBOX)


@router.post("/verify-email")
async def verify_email(body: TokenIn, request: Request, db: DbSession) -> MessageOut:
    await enforce(TOKEN_PER_IP, _ip(request))
    user = await service.consume_user_token(db, body.token, TokenPurpose.VERIFY_EMAIL)
    user.email_verified_at = user.email_verified_at or datetime.now(UTC)
    audit.record(db, request, "auth.email_verified", actor_id=user.id)
    return MessageOut(message="Your email address is verified. You can sign in now.")


@router.post("/login", response_model=AccessTokenOut, dependencies=[FromTrustedOrigin])
async def login(body: LoginIn, request: Request, db: DbSession) -> JSONResponse:
    ip = _ip(request)
    account_and_ip = f"{body.email}|{ip}"
    await enforce(LOGIN_PER_IP, ip)
    await enforce(LOGIN_PER_ACCOUNT_AND_IP, account_and_ip)
    await enforce(LOGIN_PER_ACCOUNT, body.email)

    user = await db.scalar(select(User).where(User.email == body.email))
    valid = await verify_password(user.password_hash if user else None, body.password)
    if user is None or not valid or user.disabled_at is not None:
        audit.record(db, request, "auth.login_failed", actor_id=user.id if user else None)
        await db.commit()  # keep the audit row although the request fails
        raise ApiError(401, "invalid_credentials", "The email or password is not correct.")
    if user.email_verified_at is None:
        raise ApiError(403, "email_not_verified", "Verify your email address before you sign in.")

    if needs_rehash(user.password_hash):
        user.password_hash = await hash_password(body.password)
    needs_code = await second_factor.is_on(db, user.id)
    if needs_code:
        if body.code is None:
            raise ApiError(401, "second_factor_needed", "Enter the code from your app.")
        await second_factor.check(db, request, user, body.code)
    user.last_login_at = datetime.now(UTC)
    issued = await service.start_session(
        db, user, ip, request.headers.get("user-agent"), second_factor=needs_code
    )
    audit.record(
        db,
        request,
        "auth.login",
        actor_id=user.id,
        target_type="session",
        target_id=issued.session_id,
    )
    await reset(LOGIN_PER_ACCOUNT_AND_IP, account_and_ip)
    return _session_response(issued)


@router.post("/refresh", response_model=AccessTokenOut, dependencies=[FromTrustedOrigin])
async def refresh(
    request: Request,
    db: DbSession,
    token: Annotated[str | None, Cookie(alias=REFRESH_COOKIE)] = None,
) -> JSONResponse:
    if token is None:
        raise unauthorized()
    try:
        issued = await service.rotate(db, token)
    except service.RefreshRejected as exc:
        if exc.reused_session is not None:
            log.warning("refresh_token_reuse", session_id=str(exc.reused_session.id))
            audit.record(
                db,
                request,
                "auth.refresh_reuse_detected",
                actor_id=exc.reused_session.user_id,
                target_type="session",
                target_id=exc.reused_session.id,
            )
            await db.commit()  # keep the revocation although the request fails
            user = await db.get_one(User, exc.reused_session.user_id)
            # A response with an error runs no background tasks.
            await enqueue_security_email("session_reused", user.email)
        raise unauthorized("Your session has ended. Sign in again.") from exc
    return _session_response(issued)


@router.post("/logout", status_code=204, dependencies=[FromTrustedOrigin])
async def logout(request: Request, db: DbSession, current: SignedIn) -> Response:
    session = await db.get_one(UserSession, current.session_id)
    session.revoked_at = datetime.now(UTC)
    session.revoked_reason = "logout"
    audit.record(
        db,
        request,
        "auth.logout",
        actor_id=current.user.id,
        target_type="session",
        target_id=session.id,
    )
    response = Response(status_code=204)
    _clear_cookie(response)
    return response


@router.post("/forgot-password", status_code=202)
async def forgot_password(body: EmailIn, request: Request) -> MessageOut:
    # The worker looks the account up, so this endpoint takes the same time for any address.
    await enforce(EMAIL_PER_IP, _ip(request))
    await enforce(EMAIL_PER_ACCOUNT, f"reset:{body.email}")
    await enqueue_account_email("reset_password", body.email)
    return MessageOut(message=CHECK_INBOX)


@router.post("/reset-password")
async def reset_password(
    body: ResetPasswordIn, request: Request, tasks: BackgroundTasks, db: DbSession
) -> MessageOut:
    await enforce(TOKEN_PER_IP, _ip(request))
    user = await service.consume_user_token(db, body.token, TokenPurpose.RESET_PASSWORD)
    user.password_hash = await hash_password(body.password)
    # The link proves control of the mailbox, which is what verification checks.
    user.email_verified_at = user.email_verified_at or datetime.now(UTC)
    await service.revoke_sessions(db, user.id, "password_reset")
    audit.record(db, request, "auth.password_reset", actor_id=user.id)
    tasks.add_task(enqueue_security_email, "password_changed", user.email)
    return MessageOut(message="Your password is changed. Sign in with the new password.")


@router.post("/change-password", status_code=204)
async def change_password(
    body: ChangePasswordIn,
    request: Request,
    tasks: BackgroundTasks,
    db: DbSession,
    current: SignedIn,
) -> None:
    await enforce(PASSWORD_CHANGE_PER_USER, str(current.user.id))
    if not await verify_password(current.user.password_hash, body.current_password):
        raise ApiError(400, "invalid_password", "The current password is not correct.")
    current.user.password_hash = await hash_password(body.new_password)
    await service.revoke_sessions(db, current.user.id, "password_change", keep=current.session_id)
    audit.record(db, request, "auth.password_changed", actor_id=current.user.id)
    tasks.add_task(enqueue_security_email, "password_changed", current.user.email)


@router.post("/delete-account", status_code=204, dependencies=[FromTrustedOrigin])
async def delete_account(
    body: DeleteAccountIn, request: Request, db: DbSession, current: SignedIn
) -> Response:
    """Delete the own account at once. What an organization recorded stays with the organization."""
    await enforce(PASSWORD_CHANGE_PER_USER, str(current.user.id))
    if not await verify_password(current.user.password_hash, body.password):
        raise ApiError(400, "invalid_password", "The password is not correct.")
    if await second_factor.is_on(db, current.user.id):
        if body.code is None:
            raise ApiError(400, "second_factor_needed", "Enter the code from your app.")
        await second_factor.check(db, request, current.user, body.code)
    if await db.get(PlatformAdmin, current.user.id) is not None:
        raise ApiError(409, "is_staff", "Whoever runs the server has to remove you first.")
    if not await db.scalar(select(func.delete_own_account())):
        raise ApiError(
            409,
            "last_owner",
            "You are the only owner of an organization. Make someone else an owner, or delete it.",
        )
    audit.record(db, request, "auth.account_deleted")
    response = Response(status_code=204)
    _clear_cookie(response)
    return response


@router.get("/me")
async def me(db: DbSession, current: SignedIn) -> MeOut:
    rows = await db.execute(
        select(OrganizationMembership, Organization, Employee.id)
        .join(Organization, Organization.id == OrganizationMembership.organization_id)
        .outerjoin(
            Employee,
            (Employee.organization_id == OrganizationMembership.organization_id)
            & (Employee.user_id == OrganizationMembership.user_id),
        )
        .where(OrganizationMembership.user_id == current.user.id)
        .options(joinedload(OrganizationMembership.role))
        .order_by(Organization.name, Organization.id)
    )
    memberships = [
        MembershipOut(
            organization_id=org.id,
            organization_name=org.name,
            organization_status=org.status,
            role_key=m.role.key,
            role_name=m.role.name,
            permissions=sorted(m.role.effective_permissions),
            employee_id=employee_id,
        )
        for m, org, employee_id in rows
    ]
    staff = await db.get(PlatformAdmin, current.user.id) is not None
    mine = {m.organization_id for m in memberships}
    for access in (
        (await db.scalars(open_support(current.user.id))).all()
        if staff and current.second_factor
        else []
    ):
        if access.organization_id in mine:
            continue
        mine.add(access.organization_id)
        await set_rls_context(db, org_id=access.organization_id)
        org = await db.get_one(Organization, access.organization_id)
        role = support_role(access)
        memberships.append(
            MembershipOut(
                organization_id=org.id,
                organization_name=org.name,
                organization_status=org.status,
                role_key=role.key,
                role_name=role.name,
                permissions=sorted(role.effective_permissions),
                employee_id=None,
                support_until=access.expires_at,
            )
        )
    return MeOut(
        user=UserOut.model_validate(current.user),
        is_platform_admin=staff,
        second_factor=current.second_factor,
        memberships=memberships,
    )


@router.get("/sessions")
async def list_sessions(db: DbSession, current: SignedIn) -> list[SessionOut]:
    rows = await db.scalars(
        select(UserSession)
        .where(
            UserSession.user_id == current.user.id,
            UserSession.revoked_at.is_(None),
            UserSession.expires_at > datetime.now(UTC),
        )
        .order_by(UserSession.last_seen_at.desc())
        .limit(100)
    )
    return [
        SessionOut(
            id=s.id,
            ip_address=s.ip_address,
            user_agent=s.user_agent,
            created_at=s.created_at,
            last_seen_at=s.last_seen_at,
            is_current=s.id == current.session_id,
        )
        for s in rows
    ]


@router.delete("/sessions/{session_id}", status_code=204)
async def revoke_session(
    session_id: uuid.UUID, request: Request, db: DbSession, current: SignedIn
) -> Response:
    session = await db.scalar(
        select(UserSession).where(
            UserSession.id == session_id,
            UserSession.user_id == current.user.id,
            UserSession.revoked_at.is_(None),
        )
    )
    if session is None:
        raise not_found("The session")
    session.revoked_at = datetime.now(UTC)
    session.revoked_reason = "user_revoked"
    audit.record(
        db,
        request,
        "auth.session_revoked",
        actor_id=current.user.id,
        target_type="session",
        target_id=session.id,
    )
    return Response(status_code=204)
