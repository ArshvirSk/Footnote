"""Auth routes — signup, login, email verification, password reset, rotating cookie sessions, and invitations."""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal
from urllib.parse import quote
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from pydantic import BaseModel, Field
from services.api.app.audit_trail import record_audit_event
from services.api.app.auth import (
    INTERNAL_ROLES,
    PORTAL_ROLES,
    AuthUser,
    MemberRole,
    _get_user_context,
    get_current_user,
    require_roles,
)
from services.api.app.auth_security import (
    ACCESS_COOKIE_NAME,
    CSRF_COOKIE_NAME,
    REFRESH_COOKIE_NAME,
    check_auth_rate_limit,
    create_signed_invite_token,
    decode_signed_invite_token,
    extract_client_ip,
    generate_opaque_token,
    hash_password,
    hash_token,
    mint_access_jwt,
    validate_csrf_for_cookie_request,
    verify_password,
)
from services.api.app.config import settings
from services.api.app.db import get_db
from services.api.app.mailer import send_auth_email
from services.api.app.schemas import MemberRoleType, MeResponse
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

router = APIRouter(prefix="/auth", tags=["auth"])


# ─────────────────────────────────────────────────────────────────────────────
# Cookie & Session Helpers
# ─────────────────────────────────────────────────────────────────────────────

def _normalize_email(email: str) -> str:
    clean = (email or "").strip().lower()
    if not clean or "@" not in clean or "." not in clean.split("@", 1)[1]:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Valid email address is required",
        )
    return clean


def _slugify_org(name: str) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "workspace"
    return f"{base[:40]}-{uuid4().hex[:6]}"


def _samesite_policy() -> Literal["lax", "strict", "none"]:
    raw = (settings.cookie_samesite or "lax").strip().lower()
    if raw == "strict":
        return "strict"
    if raw == "none":
        return "none"
    return "lax"


def _set_session_cookies(
    response: Response,
    *,
    access_jwt: str,
    refresh_token: str | None = None,
    csrf_token: str | None = None,
) -> str:
    """Attach httpOnly access/refresh cookies and double-submit CSRF cookie."""
    secure = settings.effective_cookie_secure
    samesite = _samesite_policy()
    access_max_age = max(60, settings.access_token_ttl_minutes * 60)
    refresh_max_age = max(3600, settings.refresh_token_ttl_days * 86400)
    csrf_val = csrf_token or generate_opaque_token(24)

    response.set_cookie(
        key=ACCESS_COOKIE_NAME,
        value=access_jwt,
        httponly=True,
        secure=secure,
        samesite=samesite,
        path="/",
        max_age=access_max_age,
    )
    if refresh_token is not None:
        response.set_cookie(
            key=REFRESH_COOKIE_NAME,
            value=refresh_token,
            httponly=True,
            secure=secure,
            samesite=samesite,
            path="/api/v1/auth",
            max_age=refresh_max_age,
        )
    response.set_cookie(
        key=CSRF_COOKIE_NAME,
        value=csrf_val,
        httponly=False,
        secure=secure,
        samesite=samesite,
        path="/",
        max_age=refresh_max_age,
    )
    return csrf_val


def _clear_session_cookies(response: Response) -> None:
    response.delete_cookie(key=ACCESS_COOKIE_NAME, path="/")
    response.delete_cookie(key=REFRESH_COOKIE_NAME, path="/api/v1/auth")
    response.delete_cookie(key=CSRF_COOKIE_NAME, path="/")


async def _issue_session_for_user(
    db: AsyncSession,
    response: Response,
    request: Request,
    *,
    user_id: UUID,
    email: str,
    session_version: int,
) -> tuple[str, str]:
    """Create a DB-backed refresh session and set access/refresh/CSRF cookies."""
    refresh_raw = generate_opaque_token(32)
    refresh_hash = hash_token(refresh_raw)
    expires_at = datetime.now(UTC) + timedelta(days=max(1, settings.refresh_token_ttl_days))
    ua = (request.headers.get("user-agent") or "")[:300]
    ip = extract_client_ip(request)

    await db.execute(
        text(
            """
            INSERT INTO auth_sessions (user_id, token_hash, expires_at, user_agent, ip_address)
            VALUES (:uid, :th, :exp, :ua, :ip)
            """
        ),
        {
            "uid": str(user_id),
            "th": refresh_hash,
            "exp": expires_at,
            "ua": ua,
            "ip": ip,
        },
    )

    access_jwt = mint_access_jwt(
        user_id=user_id,
        email=email,
        session_version=session_version,
    )
    _set_session_cookies(
        response,
        access_jwt=access_jwt,
        refresh_token=refresh_raw,
    )
    return access_jwt, refresh_raw


# ─────────────────────────────────────────────────────────────────────────────
# Schemas
# ─────────────────────────────────────────────────────────────────────────────

class AuthConfigResponse(BaseModel):
    dev_login_enabled: bool
    require_verified_email: bool


class SignupRequest(BaseModel):
    email: str
    password: str
    full_name: str | None = None
    org_name: str | None = None


class SignupResponse(BaseModel):
    status: str
    message: str
    user_id: UUID
    email: str
    email_verified: bool
    dev_action_url: str | None = None


class LoginRequest(BaseModel):
    email: str
    password: str


class AuthSessionResponse(BaseModel):
    user_id: UUID
    email: str
    full_name: str | None = None
    email_verified: bool = False
    org_id: UUID | None = None
    role: MemberRoleType | None = None
    client_ids: list[UUID] = Field(default_factory=list)


class VerifyEmailRequest(BaseModel):
    token: str


class ResendVerificationRequest(BaseModel):
    email: str


class ForgotPasswordRequest(BaseModel):
    email: str


class ResetPasswordRequest(BaseModel):
    token: str
    new_password: str


class MessageResponse(BaseModel):
    status: str
    message: str
    dev_action_url: str | None = None


class DevLoginRequest(BaseModel):
    email: str
    set_cookies: bool = False


class DevLoginResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user_id: UUID
    email: str


class InvitationCreateRequest(BaseModel):
    email: str
    role: MemberRole
    client_ids: list[UUID] = Field(default_factory=list)
    expires_days: int = Field(default=7, ge=1, le=30)


class InvitationItem(BaseModel):
    id: UUID
    org_id: UUID
    email: str
    role: str
    client_ids: list[UUID] = Field(default_factory=list)
    expires_at: str
    accepted_at: str | None = None
    revoked_at: str | None = None
    created_at: str
    invite_url: str | None = None


class InvitationClientRef(BaseModel):
    id: UUID
    name: str


class InvitationPreviewResponse(BaseModel):
    invite_id: UUID
    org_name: str
    email: str
    role: str
    clients: list[InvitationClientRef] = Field(default_factory=list)
    expires_at: str


class InvitationAcceptRequest(BaseModel):
    token: str
    password: str
    full_name: str | None = None


# ─────────────────────────────────────────────────────────────────────────────
# Public Auth Routes (Config, Signup, Verify, Login, Refresh, Logout, Reset)
# ─────────────────────────────────────────────────────────────────────────────

@router.get("/config", response_model=AuthConfigResponse)
async def auth_config() -> AuthConfigResponse:
    """Expose non-secret auth capabilities for the login UI."""
    return AuthConfigResponse(
        dev_login_enabled=(settings.environment or "").strip().lower() != "production",
        require_verified_email=settings.require_verified_email,
    )


@router.get("/me", response_model=MeResponse)
async def get_me(
    user: Annotated[AuthUser, Depends(get_current_user)],
) -> MeResponse:
    """Return the current user's identity, org, role, and client access."""
    return MeResponse(
        user_id=user.user_id,
        email=user.email,
        full_name=user.full_name,
        email_verified=user.email_verified,
        org_id=user.org_id,
        role=MemberRoleType(user.role.value) if user.role else None,
        client_ids=user.client_ids,
    )


@router.post("/signup", response_model=SignupResponse, status_code=status.HTTP_201_CREATED)
async def signup(
    body: SignupRequest,
    request: Request,
    response: Response,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> SignupResponse:
    """Register a new operator workspace owner with scrypt password and email verification."""
    ip = extract_client_ip(request)
    await check_auth_rate_limit(db, bucket="signup_ip", identifier=ip)

    clean_email = _normalize_email(body.email)
    pw_hash = hash_password(body.password)

    existing = await db.execute(
        text("SELECT id FROM auth.users WHERE lower(email) = :e LIMIT 1"),
        {"e": clean_email},
    )
    if existing.first() is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with that email already exists",
        )

    uid = uuid4()
    oid = uuid4()
    full_name = (body.full_name or "").strip()[:120] or None
    org_name = (body.org_name or "").strip()[:120] or f"{clean_email.split('@', 1)[0]} Workspace"
    verified_immediately = not settings.require_verified_email

    await db.execute(
        text(
            """
            INSERT INTO auth.users (
              id, email, full_name, password_hash, email_verified, email_verified_at,
              session_version, raw_user_meta_data, created_at, updated_at
            )
            VALUES (
              :uid, :email, :full_name, :pw_hash, :verified,
              CASE WHEN :verified THEN now() ELSE NULL END,
              1, '{}'::jsonb, now(), now()
            )
            """
        ),
        {
            "uid": str(uid),
            "email": clean_email,
            "full_name": full_name,
            "pw_hash": pw_hash,
            "verified": verified_immediately,
        },
    )
    await db.execute(
        text("INSERT INTO organizations (id, name, slug) VALUES (:oid, :name, :slug)"),
        {"oid": str(oid), "name": org_name, "slug": _slugify_org(org_name)},
    )
    await db.execute(
        text("INSERT INTO org_members (org_id, user_id, role) VALUES (:oid, :uid, 'owner')"),
        {"oid": str(oid), "uid": str(uid)},
    )

    raw_verify_token = generate_opaque_token(32)
    verify_url = f"{settings.app_base_url.rstrip('/')}/verify-email?token={quote(raw_verify_token)}"
    if settings.require_verified_email:
        await db.execute(
            text(
                """
                INSERT INTO auth_tokens (user_id, purpose, token_hash, expires_at)
                VALUES (:uid, 'email_verify', :th, :exp)
                """
            ),
            {
                "uid": str(uid),
                "th": hash_token(raw_verify_token),
                "exp": datetime.now(UTC) + timedelta(hours=24),
            },
        )
        await send_auth_email(
            to_email=clean_email,
            subject="Verify your Footnote email",
            kind="email_verify",
            action_url=verify_url,
            text_body=f"Verify your Footnote account by opening: {verify_url}",
            html_body=(
                f"<p>Welcome to Footnote.</p>"
                f"<p><a href='{verify_url}'>Verify your email address</a> (valid for 24 hours).</p>"
            ),
        )
    else:
        await _issue_session_for_user(
            db,
            response,
            request,
            user_id=uid,
            email=clean_email,
            session_version=1,
        )

    await record_audit_event(
        db,
        org_id=oid,
        actor=uid,
        action="auth.signup",
        entity="user",
        entity_id=uid,
        meta={"email": clean_email, "verified": verified_immediately, "ip": ip},
    )
    await db.commit()

    show_dev_url = (
        settings.environment.strip().lower() == "development"
        and not settings.smtp_host.strip()
        and settings.require_verified_email
    )
    return SignupResponse(
        status="verification_required" if settings.require_verified_email else "signed_in",
        message=(
            "Account created. Check your email to verify your address before signing in."
            if settings.require_verified_email
            else "Account created and signed in."
        ),
        user_id=uid,
        email=clean_email,
        email_verified=verified_immediately,
        dev_action_url=verify_url if show_dev_url else None,
    )


@router.post("/verify-email", response_model=MessageResponse)
async def verify_email(
    body: VerifyEmailRequest,
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> MessageResponse:
    """Verify an account email address using a single-use expiring verification token."""
    ip = extract_client_ip(request)
    await check_auth_rate_limit(db, bucket="verify_email_ip", identifier=ip)

    token_val = (body.token or "").strip()
    if not token_val:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Verification token required")

    row = (
        await db.execute(
            text(
                """
                UPDATE auth_tokens
                SET used_at = now()
                WHERE token_hash = :th
                  AND purpose = 'email_verify'
                  AND used_at IS NULL
                  AND expires_at > now()
                RETURNING user_id
                """
            ),
            {"th": hash_token(token_val)},
        )
    ).first()
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Verification link is invalid or has expired",
        )

    uid = row.user_id
    await db.execute(
        text(
            """
            UPDATE auth.users
            SET email_verified = true,
                email_verified_at = COALESCE(email_verified_at, now()),
                updated_at = now()
            WHERE id = :uid
            """
        ),
        {"uid": str(uid)},
    )
    org_id, _, _ = await _get_user_context(uid, db)
    await record_audit_event(
        db,
        org_id=org_id,
        actor=uid,
        action="auth.email_verified",
        entity="user",
        entity_id=uid,
        meta={"ip": ip},
    )
    await db.commit()
    return MessageResponse(status="verified", message="Email address verified. You may now sign in.")


@router.post("/resend-verification", response_model=MessageResponse)
async def resend_verification(
    body: ResendVerificationRequest,
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> MessageResponse:
    """Re-send verification email without disclosing account existence."""
    ip = extract_client_ip(request)
    clean_email = _normalize_email(body.email)
    await check_auth_rate_limit(db, bucket="resend_verify_ip", identifier=ip)
    await check_auth_rate_limit(db, bucket="resend_verify_email", identifier=clean_email, max_requests=5, window_seconds=300)

    row = (
        await db.execute(
            text("SELECT id, email_verified FROM auth.users WHERE lower(email) = :e LIMIT 1"),
            {"e": clean_email},
        )
    ).first()
    dev_url: str | None = None
    if row is not None and not bool(row.email_verified):
        await db.execute(
            text(
                """
                UPDATE auth_tokens
                SET used_at = now()
                WHERE user_id = :uid AND purpose = 'email_verify' AND used_at IS NULL
                """
            ),
            {"uid": str(row.id)},
        )
        raw_tok = generate_opaque_token(32)
        verify_url = f"{settings.app_base_url.rstrip('/')}/verify-email?token={quote(raw_tok)}"
        await db.execute(
            text(
                """
                INSERT INTO auth_tokens (user_id, purpose, token_hash, expires_at)
                VALUES (:uid, 'email_verify', :th, :exp)
                """
            ),
            {
                "uid": str(row.id),
                "th": hash_token(raw_tok),
                "exp": datetime.now(UTC) + timedelta(hours=24),
            },
        )
        await send_auth_email(
            to_email=clean_email,
            subject="Verify your Footnote email",
            kind="email_verify",
            action_url=verify_url,
            text_body=f"Verify your Footnote account by opening: {verify_url}",
            html_body=f"<p><a href='{verify_url}'>Verify your email address</a> (valid for 24 hours).</p>",
        )
        if settings.environment.strip().lower() == "development" and not settings.smtp_host.strip():
            dev_url = verify_url
        await db.commit()

    return MessageResponse(
        status="sent",
        message="If an unverified account exists for that email, a fresh verification link has been sent.",
        dev_action_url=dev_url,
    )


@router.post("/login", response_model=AuthSessionResponse)
async def login(
    body: LoginRequest,
    request: Request,
    response: Response,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> AuthSessionResponse:
    """Verify email + scrypt password, enforce lockout/rate limits, and set httpOnly session cookies."""
    ip = extract_client_ip(request)
    clean_email = _normalize_email(body.email)
    await check_auth_rate_limit(db, bucket="login_ip", identifier=ip)
    await check_auth_rate_limit(
        db,
        bucket="login_email",
        identifier=clean_email,
        max_requests=max(5, settings.auth_rate_limit_max),
        window_seconds=settings.auth_rate_limit_window_seconds,
    )

    row = (
        await db.execute(
            text(
                """
                SELECT id, email, full_name, password_hash, email_verified,
                       session_version, failed_login_attempts, locked_until
                FROM auth.users
                WHERE lower(email) = :e
                LIMIT 1
                """
            ),
            {"e": clean_email},
        )
    ).first()

    if row is None:
        await record_audit_event(
            db,
            action="auth.login_failed",
            entity="user",
            meta={"email": clean_email, "reason": "unknown_user", "ip": ip},
        )
        await db.commit()
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password")

    uid = row.id
    org_id, role, client_ids = await _get_user_context(uid, db)

    now = datetime.now(UTC)
    if row.locked_until is not None:
        locked_until = row.locked_until if row.locked_until.tzinfo else row.locked_until.replace(tzinfo=UTC)
        if locked_until > now:
            retry_secs = max(1, int((locked_until - now).total_seconds()))
            await record_audit_event(
                db,
                org_id=org_id,
                actor=uid,
                action="auth.login_blocked_locked",
                entity="user",
                entity_id=uid,
                meta={"email": clean_email, "ip": ip},
            )
            await db.commit()
            raise HTTPException(
                status_code=status.HTTP_423_LOCKED,
                detail="Account temporarily locked due to repeated failed sign-in attempts.",
                headers={"Retry-After": str(retry_secs)},
            )

    if not verify_password(body.password, row.password_hash):
        attempts = int(row.failed_login_attempts or 0) + 1
        threshold = max(1, settings.auth_lockout_threshold)
        lock_until = now + timedelta(minutes=max(1, settings.auth_lockout_minutes)) if attempts >= threshold else None
        await db.execute(
            text(
                """
                UPDATE auth.users
                SET failed_login_attempts = :attempts,
                    locked_until = :locked_until,
                    updated_at = now()
                WHERE id = :uid
                """
            ),
            {
                "uid": str(uid),
                "attempts": attempts,
                "locked_until": lock_until,
            },
        )
        await record_audit_event(
            db,
            org_id=org_id,
            actor=uid,
            action="auth.account_locked" if lock_until else "auth.login_failed",
            entity="user",
            entity_id=uid,
            meta={"email": clean_email, "attempts": attempts, "ip": ip},
        )
        await db.commit()
        if lock_until:
            raise HTTPException(
                status_code=status.HTTP_423_LOCKED,
                detail="Account locked due to too many failed sign-in attempts. Reset your password or try later.",
                headers={"Retry-After": str(settings.auth_lockout_minutes * 60)},
            )
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password")

    if settings.require_verified_email and not bool(row.email_verified):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Email not verified. Please verify your email address before signing in.",
        )

    sv = int(row.session_version or 1)
    await db.execute(
        text(
            """
            UPDATE auth.users
            SET failed_login_attempts = 0,
                locked_until = NULL,
                updated_at = now()
            WHERE id = :uid
            """
        ),
        {"uid": str(uid)},
    )
    await _issue_session_for_user(
        db,
        response,
        request,
        user_id=uid,
        email=row.email or clean_email,
        session_version=sv,
    )
    await record_audit_event(
        db,
        org_id=org_id,
        actor=uid,
        action="auth.login",
        entity="user",
        entity_id=uid,
        meta={"email": clean_email, "method": "password", "ip": ip},
    )
    await db.commit()

    return AuthSessionResponse(
        user_id=uid,
        email=row.email or clean_email,
        full_name=row.full_name,
        email_verified=bool(row.email_verified),
        org_id=org_id,
        role=MemberRoleType(role.value) if role else None,
        client_ids=client_ids,
    )


@router.post("/refresh", response_model=AuthSessionResponse)
async def refresh_session(
    request: Request,
    response: Response,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> AuthSessionResponse:
    """Rotate refresh cookie and mint a fresh short-lived access cookie (CSRF protected)."""
    validate_csrf_for_cookie_request(request)

    raw_refresh = (request.cookies.get(REFRESH_COOKIE_NAME) or "").strip()
    if not raw_refresh:
        _clear_session_cookies(response)
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Missing refresh session")

    row = (
        await db.execute(
            text(
                """
                SELECT s.id AS session_id, s.user_id, s.expires_at, s.revoked_at,
                       u.email, u.full_name, u.email_verified, u.session_version
                FROM auth_sessions s
                JOIN auth.users u ON u.id = s.user_id
                WHERE s.token_hash = :th
                LIMIT 1
                """
            ),
            {"th": hash_token(raw_refresh)},
        )
    ).first()
    if row is None:
        _clear_session_cookies(response)
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid refresh session")

    uid = row.user_id
    if row.revoked_at is not None:
        # Refresh token reuse detected -> revoke ALL sessions and bump session_version.
        await db.execute(
            text("UPDATE auth_sessions SET revoked_at = COALESCE(revoked_at, now()) WHERE user_id = :uid"),
            {"uid": str(uid)},
        )
        await db.execute(
            text("UPDATE auth.users SET session_version = session_version + 1 WHERE id = :uid"),
            {"uid": str(uid)},
        )
        org_id, _, _ = await _get_user_context(uid, db)
        await record_audit_event(
            db,
            org_id=org_id,
            actor=uid,
            action="auth.refresh_reuse_detected",
            entity="user",
            entity_id=uid,
            meta={"ip": extract_client_ip(request)},
        )
        await db.commit()
        _clear_session_cookies(response)
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Session revoked")

    exp = row.expires_at if row.expires_at.tzinfo else row.expires_at.replace(tzinfo=UTC)
    if exp <= datetime.now(UTC):
        await db.execute(
            text("UPDATE auth_sessions SET revoked_at = now() WHERE id = :sid"),
            {"sid": str(row.session_id)},
        )
        await db.commit()
        _clear_session_cookies(response)
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Refresh session expired")

    new_refresh = generate_opaque_token(32)
    new_exp = datetime.now(UTC) + timedelta(days=max(1, settings.refresh_token_ttl_days))
    new_row = (
        await db.execute(
            text(
                """
                INSERT INTO auth_sessions (user_id, token_hash, expires_at, user_agent, ip_address)
                VALUES (:uid, :th, :exp, :ua, :ip)
                RETURNING id
                """
            ),
            {
                "uid": str(uid),
                "th": hash_token(new_refresh),
                "exp": new_exp,
                "ua": (request.headers.get("user-agent") or "")[:300],
                "ip": extract_client_ip(request),
            },
        )
    ).first()
    new_sid = new_row.id if new_row else None

    await db.execute(
        text("UPDATE auth_sessions SET revoked_at = now(), replaced_by = :new_sid, last_used_at = now() WHERE id = :sid"),
        {"sid": str(row.session_id), "new_sid": str(new_sid) if new_sid else None},
    )

    sv = int(row.session_version or 1)
    access_jwt = mint_access_jwt(user_id=uid, email=row.email or "", session_version=sv)
    _set_session_cookies(response, access_jwt=access_jwt, refresh_token=new_refresh)
    await db.commit()

    org_id, role, client_ids = await _get_user_context(uid, db)
    return AuthSessionResponse(
        user_id=uid,
        email=row.email or "",
        full_name=row.full_name,
        email_verified=bool(row.email_verified),
        org_id=org_id,
        role=MemberRoleType(role.value) if role else None,
        client_ids=client_ids,
    )


@router.post("/logout", response_model=MessageResponse)
async def logout_current(
    request: Request,
    response: Response,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> MessageResponse:
    """Revoke the current refresh session and clear httpOnly auth cookies."""
    auth_header = (request.headers.get("authorization") or "").strip()
    if not auth_header and (request.cookies.get(ACCESS_COOKIE_NAME) or request.cookies.get(REFRESH_COOKIE_NAME)):
        validate_csrf_for_cookie_request(request)

    raw_refresh = (request.cookies.get(REFRESH_COOKIE_NAME) or "").strip()
    if raw_refresh:
        row = (
            await db.execute(
                text(
                    """
                    UPDATE auth_sessions
                    SET revoked_at = COALESCE(revoked_at, now())
                    WHERE token_hash = :th
                    RETURNING user_id
                    """
                ),
                {"th": hash_token(raw_refresh)},
            )
        ).first()
        if row is not None:
            org_id, _, _ = await _get_user_context(row.user_id, db)
            await record_audit_event(
                db,
                org_id=org_id,
                actor=row.user_id,
                action="auth.logout",
                entity="user",
                entity_id=row.user_id,
            )
            await db.commit()

    _clear_session_cookies(response)
    return MessageResponse(status="logged_out", message="Signed out cleanly.")


@router.post("/logout-all", response_model=MessageResponse)
async def logout_everywhere(
    response: Response,
    user: Annotated[AuthUser, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> MessageResponse:
    """Revoke every active refresh session and invalidate all issued access JWTs globally."""
    await db.execute(
        text("UPDATE auth_sessions SET revoked_at = COALESCE(revoked_at, now()) WHERE user_id = :uid"),
        {"uid": str(user.user_id)},
    )
    await db.execute(
        text("UPDATE auth.users SET session_version = session_version + 1, updated_at = now() WHERE id = :uid"),
        {"uid": str(user.user_id)},
    )
    await record_audit_event(
        db,
        org_id=user.org_id,
        actor=user.user_id,
        action="auth.logout_all",
        entity="user",
        entity_id=user.user_id,
    )
    await db.commit()
    _clear_session_cookies(response)
    return MessageResponse(status="logged_out_all", message="Signed out across all active sessions.")


@router.post("/forgot-password", response_model=MessageResponse)
async def forgot_password(
    body: ForgotPasswordRequest,
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> MessageResponse:
    """Issue a one-time expiring password reset email without disclosing account existence."""
    ip = extract_client_ip(request)
    clean_email = _normalize_email(body.email)
    await check_auth_rate_limit(db, bucket="forgot_pw_ip", identifier=ip)
    await check_auth_rate_limit(db, bucket="forgot_pw_email", identifier=clean_email, max_requests=5, window_seconds=300)

    row = (
        await db.execute(
            text("SELECT id FROM auth.users WHERE lower(email) = :e LIMIT 1"),
            {"e": clean_email},
        )
    ).first()
    dev_url: str | None = None
    if row is not None:
        uid = row.id
        await db.execute(
            text(
                """
                UPDATE auth_tokens
                SET used_at = now()
                WHERE user_id = :uid AND purpose = 'password_reset' AND used_at IS NULL
                """
            ),
            {"uid": str(uid)},
        )
        raw_tok = generate_opaque_token(32)
        reset_url = f"{settings.app_base_url.rstrip('/')}/reset-password?token={quote(raw_tok)}"
        await db.execute(
            text(
                """
                INSERT INTO auth_tokens (user_id, purpose, token_hash, expires_at)
                VALUES (:uid, 'password_reset', :th, :exp)
                """
            ),
            {
                "uid": str(uid),
                "th": hash_token(raw_tok),
                "exp": datetime.now(UTC) + timedelta(hours=1),
            },
        )
        await send_auth_email(
            to_email=clean_email,
            subject="Reset your Footnote password",
            kind="password_reset",
            action_url=reset_url,
            text_body=f"Reset your Footnote password using this 1-hour link: {reset_url}",
            html_body=f"<p><a href='{reset_url}'>Reset your password</a> (valid for 1 hour).</p>",
        )
        org_id, _, _ = await _get_user_context(uid, db)
        await record_audit_event(
            db,
            org_id=org_id,
            actor=uid,
            action="auth.password_reset_requested",
            entity="user",
            entity_id=uid,
            meta={"ip": ip},
        )
        await db.commit()
        if settings.environment.strip().lower() == "development" and not settings.smtp_host.strip():
            dev_url = reset_url

    return MessageResponse(
        status="sent",
        message="If an account with that email exists, a password reset link has been sent.",
        dev_action_url=dev_url,
    )


@router.post("/reset-password", response_model=MessageResponse)
async def reset_password(
    body: ResetPasswordRequest,
    request: Request,
    response: Response,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> MessageResponse:
    """Consume a single-use reset token, update password hash, and revoke all prior sessions."""
    ip = extract_client_ip(request)
    await check_auth_rate_limit(db, bucket="reset_pw_ip", identifier=ip)

    token_val = (body.token or "").strip()
    if not token_val:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Reset token required")

    pw_hash = hash_password(body.new_password)

    row = (
        await db.execute(
            text(
                """
                UPDATE auth_tokens
                SET used_at = now()
                WHERE token_hash = :th
                  AND purpose = 'password_reset'
                  AND used_at IS NULL
                  AND expires_at > now()
                RETURNING user_id
                """
            ),
            {"th": hash_token(token_val)},
        )
    ).first()
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Password reset link is invalid or has expired",
        )

    uid = row.user_id
    await db.execute(
        text(
            """
            UPDATE auth.users
            SET password_hash = :pw,
                email_verified = true,
                email_verified_at = COALESCE(email_verified_at, now()),
                session_version = session_version + 1,
                failed_login_attempts = 0,
                locked_until = NULL,
                updated_at = now()
            WHERE id = :uid
            """
        ),
        {"uid": str(uid), "pw": pw_hash},
    )
    await db.execute(
        text("UPDATE auth_sessions SET revoked_at = COALESCE(revoked_at, now()) WHERE user_id = :uid"),
        {"uid": str(uid)},
    )
    org_id, _, _ = await _get_user_context(uid, db)
    await record_audit_event(
        db,
        org_id=org_id,
        actor=uid,
        action="auth.password_reset",
        entity="user",
        entity_id=uid,
        meta={"ip": ip},
    )
    await db.commit()
    _clear_session_cookies(response)
    return MessageResponse(status="password_updated", message="Password updated. Please sign in with your new password.")


# ─────────────────────────────────────────────────────────────────────────────
# Invitations (Signed, Expiring, Single-Use, Role-Enforced Server-Side)
# ─────────────────────────────────────────────────────────────────────────────

@router.post("/invitations", response_model=InvitationItem, status_code=status.HTTP_201_CREATED)
async def create_invitation(
    body: InvitationCreateRequest,
    user: Annotated[AuthUser, Depends(require_roles(MemberRole.OWNER, MemberRole.ADMIN, MemberRole.STRATEGIST))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> InvitationItem:
    """Create a signed, expiring, single-use invitation link for client or team users."""
    if not user.org_id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Organization membership required")

    if user.role == MemberRole.STRATEGIST and body.role not in PORTAL_ROLES:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Strategists may only invite client_approver or client_viewer stakeholders",
        )

    clean_email = _normalize_email(body.email)
    unique_cids = list(dict.fromkeys(body.client_ids))

    if body.role in PORTAL_ROLES:
        if not unique_cids:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="At least one website must be selected for client invitations",
            )
        valid_rows = (
            await db.execute(
                text("SELECT id FROM clients WHERE org_id = :oid AND id = ANY(:cids)"),
                {"oid": str(user.org_id), "cids": [str(c) for c in unique_cids]},
            )
        ).all()
        valid_set = {r.id for r in valid_rows}
        if len(valid_set) != len(unique_cids):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="One or more selected websites do not belong to your organization",
            )
    else:
        unique_cids = []

    invite_id = uuid4()
    expires_at = datetime.now(UTC) + timedelta(days=body.expires_days)
    signed_token, jti_hash = create_signed_invite_token(
        invite_id=invite_id,
        org_id=user.org_id,
        email=clean_email,
        role=body.role.value,
        expires_at=expires_at,
    )

    row = (
        await db.execute(
            text(
                """
                INSERT INTO user_invitations (
                  id, org_id, email, role, client_ids, token_hash, invited_by, expires_at
                )
                VALUES (
                  :id, :oid, :email, :role, :cids, :th, :invited_by, :exp
                )
                RETURNING created_at
                """
            ),
            {
                "id": str(invite_id),
                "oid": str(user.org_id),
                "email": clean_email,
                "role": body.role.value,
                "cids": unique_cids,
                "th": jti_hash,
                "invited_by": str(user.user_id),
                "exp": expires_at,
            },
        )
    ).first()

    invite_url = f"{settings.app_base_url.rstrip('/')}/invite?token={quote(signed_token)}"
    await send_auth_email(
        to_email=clean_email,
        subject="You have been invited to Footnote",
        kind="invitation",
        action_url=invite_url,
        text_body=f"You have been invited to Footnote as {body.role.value}. Accept within {body.expires_days} days: {invite_url}",
        html_body=(
            f"<p>You have been invited to Footnote with role <strong>{body.role.value}</strong>.</p>"
            f"<p><a href='{invite_url}'>Accept invitation</a> (single-use link, valid {body.expires_days} days).</p>"
        ),
    )
    await record_audit_event(
        db,
        org_id=user.org_id,
        actor=user.user_id,
        action="user.invited",
        entity="invitation",
        entity_id=invite_id,
        meta={
            "email": clean_email,
            "role": body.role.value,
            "client_ids": [str(c) for c in unique_cids],
            "expires_at": expires_at.isoformat(),
        },
    )
    await db.commit()

    return InvitationItem(
        id=invite_id,
        org_id=user.org_id,
        email=clean_email,
        role=body.role.value,
        client_ids=unique_cids,
        expires_at=expires_at.isoformat(),
        created_at=row.created_at.isoformat() if row and row.created_at else datetime.now(UTC).isoformat(),
        invite_url=invite_url,
    )


@router.get("/invitations", response_model=list[InvitationItem])
async def list_invitations(
    user: Annotated[AuthUser, Depends(require_roles(MemberRole.OWNER, MemberRole.ADMIN, MemberRole.STRATEGIST))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> list[InvitationItem]:
    """List invitations created for the caller's organization."""
    if not user.org_id:
        return []
    rows = (
        await db.execute(
            text(
                """
                SELECT id, org_id, email, role, client_ids, expires_at, accepted_at, revoked_at, created_at
                FROM user_invitations
                WHERE org_id = :oid
                ORDER BY created_at DESC
                LIMIT 100
                """
            ),
            {"oid": str(user.org_id)},
        )
    ).all()
    return [
        InvitationItem(
            id=r.id,
            org_id=r.org_id,
            email=r.email,
            role=str(r.role),
            client_ids=list(r.client_ids or []),
            expires_at=r.expires_at.isoformat(),
            accepted_at=r.accepted_at.isoformat() if r.accepted_at else None,
            revoked_at=r.revoked_at.isoformat() if r.revoked_at else None,
            created_at=r.created_at.isoformat(),
        )
        for r in rows
    ]


@router.post("/invitations/{invite_id}/revoke", response_model=MessageResponse)
async def revoke_invitation(
    invite_id: UUID,
    user: Annotated[AuthUser, Depends(require_roles(MemberRole.OWNER, MemberRole.ADMIN, MemberRole.STRATEGIST))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> MessageResponse:
    """Revoke an unused invitation so its signed link can never be accepted."""
    if not user.org_id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Organization membership required")

    row = (
        await db.execute(
            text(
                """
                UPDATE user_invitations
                SET revoked_at = now()
                WHERE id = :iid AND org_id = :oid AND accepted_at IS NULL AND revoked_at IS NULL
                RETURNING id, email
                """
            ),
            {"iid": str(invite_id), "oid": str(user.org_id)},
        )
    ).first()
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Pending invitation not found")

    await record_audit_event(
        db,
        org_id=user.org_id,
        actor=user.user_id,
        action="user.invite_revoked",
        entity="invitation",
        entity_id=invite_id,
        meta={"email": row.email},
    )
    await db.commit()
    return MessageResponse(status="revoked", message="Invitation revoked.")


@router.get("/invitations/preview", response_model=InvitationPreviewResponse)
async def preview_invitation(
    token: Annotated[str, Query(min_length=10)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> InvitationPreviewResponse:
    """Inspect a signed invitation without consuming it (shows target org, role, and websites)."""
    claims = decode_signed_invite_token(token.strip())
    inv = (
        await db.execute(
            text(
                """
                SELECT i.id, i.org_id, o.name AS org_name, i.email, i.role, i.client_ids, i.expires_at
                FROM user_invitations i
                JOIN organizations o ON o.id = i.org_id
                WHERE i.id = :iid
                  AND i.token_hash = :th
                  AND i.accepted_at IS NULL
                  AND i.revoked_at IS NULL
                  AND i.expires_at > now()
                LIMIT 1
                """
            ),
            {"iid": claims["iid"], "th": hash_token(claims["jti"])},
        )
    ).first()
    if inv is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invitation link is invalid, already used, revoked, or expired",
        )

    c_refs: list[InvitationClientRef] = []
    if inv.client_ids:
        c_rows = (
            await db.execute(
                text("SELECT id, name FROM clients WHERE id = ANY(:cids) ORDER BY name"),
                {"cids": [str(c) for c in inv.client_ids]},
            )
        ).all()
        c_refs = [InvitationClientRef(id=r.id, name=r.name) for r in c_rows]

    return InvitationPreviewResponse(
        invite_id=inv.id,
        org_name=inv.org_name,
        email=inv.email,
        role=str(inv.role),
        clients=c_refs,
        expires_at=inv.expires_at.isoformat(),
    )


@router.post("/invitations/accept", response_model=AuthSessionResponse)
async def accept_invitation(
    body: InvitationAcceptRequest,
    request: Request,
    response: Response,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> AuthSessionResponse:
    """Consume a signed, single-use invitation link and bind the server-side role & workspace cookies."""
    ip = extract_client_ip(request)
    await check_auth_rate_limit(db, bucket="accept_invite_ip", identifier=ip)

    claims = decode_signed_invite_token(body.token.strip())
    pw_hash = hash_password(body.password)

    # Atomically claim the invitation (prevents replay or concurrent double-acceptance)
    inv = (
        await db.execute(
            text(
                """
                UPDATE user_invitations
                SET accepted_at = now()
                WHERE id = :iid
                  AND token_hash = :th
                  AND accepted_at IS NULL
                  AND revoked_at IS NULL
                  AND expires_at > now()
                RETURNING id, org_id, email, role, client_ids
                """
            ),
            {"iid": claims["iid"], "th": hash_token(claims["jti"])},
        )
    ).first()
    if inv is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invitation link is invalid, already used, revoked, or expired",
        )

    clean_email = inv.email.strip().lower()
    full_name = (body.full_name or "").strip()[:120] or None
    assigned_role = MemberRole(str(inv.role))
    assigned_cids = list(inv.client_ids or [])

    existing = (
        await db.execute(
            text("SELECT id, session_version FROM auth.users WHERE lower(email) = :e LIMIT 1"),
            {"e": clean_email},
        )
    ).first()
    if existing is not None:
        uid = existing.id
        sv = int(existing.session_version or 1) + 1
        await db.execute(
            text(
                """
                UPDATE auth.users
                SET password_hash = :pw,
                    full_name = COALESCE(:full_name, full_name),
                    email_verified = true,
                    email_verified_at = COALESCE(email_verified_at, now()),
                    session_version = :sv,
                    failed_login_attempts = 0,
                    locked_until = NULL,
                    updated_at = now()
                WHERE id = :uid
                """
            ),
            {"uid": str(uid), "pw": pw_hash, "full_name": full_name, "sv": sv},
        )
    else:
        uid = uuid4()
        sv = 1
        await db.execute(
            text(
                """
                INSERT INTO auth.users (
                  id, email, full_name, password_hash, email_verified, email_verified_at,
                  session_version, raw_user_meta_data, created_at, updated_at
                )
                VALUES (:uid, :email, :full_name, :pw, true, now(), 1, '{}'::jsonb, now(), now())
                """
            ),
            {"uid": str(uid), "email": clean_email, "full_name": full_name, "pw": pw_hash},
        )

    await db.execute(
        text("UPDATE user_invitations SET accepted_user_id = :uid WHERE id = :iid"),
        {"uid": str(uid), "iid": str(inv.id)},
    )

    if assigned_role in INTERNAL_ROLES:
        await db.execute(text("DELETE FROM client_members WHERE user_id = :uid"), {"uid": str(uid)})
        await db.execute(
            text(
                """
                INSERT INTO org_members (org_id, user_id, role)
                VALUES (:oid, :uid, :role)
                ON CONFLICT (org_id, user_id) DO UPDATE SET role = EXCLUDED.role
                """
            ),
            {"oid": str(inv.org_id), "uid": str(uid), "role": assigned_role.value},
        )
    else:
        await db.execute(text("DELETE FROM org_members WHERE user_id = :uid"), {"uid": str(uid)})
        await db.execute(text("DELETE FROM client_members WHERE user_id = :uid"), {"uid": str(uid)})
        for cid in assigned_cids:
            await db.execute(
                text(
                    """
                    INSERT INTO client_members (client_id, user_id, role)
                    VALUES (:cid, :uid, :role)
                    ON CONFLICT (client_id, user_id) DO UPDATE SET role = EXCLUDED.role
                    """
                ),
                {"cid": str(cid), "uid": str(uid), "role": assigned_role.value},
            )

    await _issue_session_for_user(
        db,
        response,
        request,
        user_id=uid,
        email=clean_email,
        session_version=sv,
    )
    await record_audit_event(
        db,
        org_id=inv.org_id,
        actor=uid,
        action="user.invite_accepted",
        entity="invitation",
        entity_id=inv.id,
        meta={
            "email": clean_email,
            "role": assigned_role.value,
            "client_ids": [str(c) for c in assigned_cids],
            "ip": ip,
        },
    )
    await db.commit()

    org_id, role, client_ids = await _get_user_context(uid, db)
    return AuthSessionResponse(
        user_id=uid,
        email=clean_email,
        full_name=full_name,
        email_verified=True,
        org_id=org_id,
        role=MemberRoleType(role.value) if role else None,
        client_ids=client_ids,
    )


# ─────────────────────────────────────────────────────────────────────────────
# Development-Only Login (Strictly Disabled in Production)
# ─────────────────────────────────────────────────────────────────────────────

@router.post("/dev-login", response_model=DevLoginResponse)
async def dev_login(
    body: DevLoginRequest,
    response: Response,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> DevLoginResponse:
    """Development-only login: exchange a seeded email for an HS256 JWT + httpOnly cookie.

    Disabled (returns 404) when ENVIRONMENT=production.
    """
    if settings.environment == "production":
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")

    result = await db.execute(
        text("SELECT id, email, session_version FROM auth.users WHERE lower(email) = lower(:email) LIMIT 1"),
        {"email": body.email},
    )
    row = result.first()
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No user with that email — run `python -m services.api.scripts.seed` first",
        )

    sv = int(row.session_version or 1)
    token = mint_access_jwt(
        user_id=row.id,
        email=row.email or body.email,
        session_version=sv,
        expires_delta=timedelta(hours=12),
        issuer="footnote-dev",
    )
    if body.set_cookies:
        _set_session_cookies(response, access_jwt=token)
    return DevLoginResponse(access_token=token, user_id=row.id, email=row.email or body.email)
