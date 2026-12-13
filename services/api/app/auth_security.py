"""Authentication security helpers: scrypt passwords, signed tokens, CSRF, and rate limiting."""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
from datetime import UTC, datetime, timedelta
from uuid import UUID

import jwt
from fastapi import HTTPException, Request, status
from jwt import PyJWTError
from services.api.app.config import settings
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

SCRYPT_N = 16384
SCRYPT_R = 8
SCRYPT_P = 1
SCRYPT_DKLEN = 32
MIN_PASSWORD_LEN = 8
MAX_PASSWORD_LEN = 128

ACCESS_COOKIE_NAME = "footnote_access"
REFRESH_COOKIE_NAME = "footnote_refresh"
CSRF_COOKIE_NAME = "footnote_csrf"
CSRF_HEADER_NAME = "x-csrf-token"


def validate_password_strength(password: str) -> str:
    """Validate basic password policy before hashing."""
    if not password or len(password) < MIN_PASSWORD_LEN:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Password must be at least {MIN_PASSWORD_LEN} characters long",
        )
    if len(password) > MAX_PASSWORD_LEN:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Password must not exceed {MAX_PASSWORD_LEN} characters",
        )
    if not password.strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Password cannot be blank whitespace",
        )
    return password


def hash_password(password: str) -> str:
    """Hash a password with per-user salt using stdlib scrypt."""
    validate_password_strength(password)
    salt = secrets.token_bytes(16)
    dk = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=SCRYPT_N,
        r=SCRYPT_R,
        p=SCRYPT_P,
        dklen=SCRYPT_DKLEN,
    )
    salt_b64 = base64.urlsafe_b64encode(salt).decode("ascii")
    dk_b64 = base64.urlsafe_b64encode(dk).decode("ascii")
    return f"scrypt${SCRYPT_N}${SCRYPT_R}${SCRYPT_P}${salt_b64}${dk_b64}"


def verify_password(password: str, stored_hash: str | None) -> bool:
    """Constant-time verification of password against stored scrypt hash."""
    if not password or not stored_hash:
        return False
    parts = stored_hash.split("$")
    if len(parts) != 6 or parts[0] != "scrypt":
        return False
    try:
        n = int(parts[1])
        r = int(parts[2])
        p = int(parts[3])
        salt = base64.urlsafe_b64decode(parts[4].encode("ascii"))
        expected = base64.urlsafe_b64decode(parts[5].encode("ascii"))
    except Exception:
        return False
    if len(expected) == 0:
        return False
    derived = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=n,
        r=r,
        p=p,
        dklen=len(expected),
    )
    return hmac.compare_digest(derived, expected)


def generate_opaque_token(nbytes: int = 32) -> str:
    """Generate a high-entropy URL-safe opaque token."""
    return secrets.token_urlsafe(nbytes)


def hash_token(raw_token: str) -> str:
    """One-way SHA-256 hex digest used to store opaque tokens safely in Postgres."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def mint_access_jwt(
    *,
    user_id: UUID,
    email: str,
    session_version: int,
    expires_delta: timedelta | None = None,
    issuer: str = "footnote-auth",
) -> str:
    """Mint a short-lived HS256 JWT including session_version for instant global revocation."""
    now = datetime.now(UTC)
    ttl = expires_delta or timedelta(minutes=max(1, settings.access_token_ttl_minutes))
    return str(
        jwt.encode(
            {
                "sub": str(user_id),
                "email": email,
                "sv": int(session_version),
                "iat": now,
                "exp": now + ttl,
                "iss": issuer,
            },
            settings.supabase_jwt_secret,
            algorithm="HS256",
        )
    )


def create_signed_invite_token(
    *,
    invite_id: UUID,
    org_id: UUID,
    email: str,
    role: str,
    expires_at: datetime,
) -> tuple[str, str]:
    """Create a signed expiring JWT invitation token paired with a single-use JTI hash."""
    jti = generate_opaque_token(24)
    token = str(
        jwt.encode(
            {
                "typ": "invite",
                "iid": str(invite_id),
                "oid": str(org_id),
                "email": email,
                "role": role,
                "jti": jti,
                "exp": int(expires_at.timestamp()),
                "iss": "footnote-invite",
            },
            settings.supabase_jwt_secret,
            algorithm="HS256",
        )
    )
    return token, hash_token(jti)


def decode_signed_invite_token(token: str) -> dict[str, str]:
    """Verify invitation JWT signature and expiry; returns claims or raises 400."""
    try:
        payload = jwt.decode(
            token,
            settings.supabase_jwt_secret,
            algorithms=["HS256"],
            options={"verify_aud": False},
        )
    except PyJWTError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invitation link is invalid or has expired",
        ) from exc

    if payload.get("typ") != "invite" or not payload.get("iid") or not payload.get("jti"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invitation link is invalid",
        )
    return {
        "iid": str(payload["iid"]),
        "oid": str(payload.get("oid", "")),
        "email": str(payload.get("email", "")),
        "role": str(payload.get("role", "")),
        "jti": str(payload["jti"]),
    }


def extract_client_ip(request: Request) -> str:
    """Best-effort caller IP for rate limiting & audit metadata."""
    fwd = request.headers.get("x-forwarded-for", "").strip()
    if fwd:
        return fwd.split(",")[0].strip()[:64]
    if request.client and request.client.host:
        return str(request.client.host)[:64]
    return "unknown"


async def check_auth_rate_limit(
    db: AsyncSession,
    *,
    bucket: str,
    identifier: str,
    max_requests: int | None = None,
    window_seconds: int | None = None,
) -> None:
    """Atomic DB-backed fixed-window rate limiter; raises HTTP 429 when exceeded."""
    limit = max_requests if max_requests is not None else settings.auth_rate_limit_max
    window = window_seconds if window_seconds is not None else settings.auth_rate_limit_window_seconds
    if limit <= 0 or window <= 0:
        return

    rate_key = f"{bucket}:{identifier}"[:180]
    row = (
        await db.execute(
            text(
                """
                INSERT INTO auth_rate_limits (rate_key, window_started_at, request_count)
                VALUES (:k, now(), 1)
                ON CONFLICT (rate_key) DO UPDATE SET
                  request_count = CASE
                    WHEN auth_rate_limits.window_started_at < now() - make_interval(secs => :win)
                      THEN 1
                    ELSE auth_rate_limits.request_count + 1
                  END,
                  window_started_at = CASE
                    WHEN auth_rate_limits.window_started_at < now() - make_interval(secs => :win)
                      THEN now()
                    ELSE auth_rate_limits.window_started_at
                  END
                RETURNING request_count,
                  GREATEST(1, EXTRACT(EPOCH FROM (window_started_at + make_interval(secs => :win) - now()))::int) AS retry_after
                """
            ),
            {"k": rate_key, "win": int(window)},
        )
    ).first()
    # Persist the incremented attempt counter immediately even if the endpoint later returns 401/400/429.
    await db.commit()

    if row and int(row.request_count) > limit:
        retry_after = max(1, int(row.retry_after or window))
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many authentication attempts. Please try again shortly.",
            headers={"Retry-After": str(retry_after)},
        )


def validate_csrf_for_cookie_request(request: Request) -> None:
    """Validate double-submit CSRF cookie + header and optional Origin check for cookie-authed mutations."""
    if request.method.upper() in {"GET", "HEAD", "OPTIONS"}:
        return

    csrf_cookie = (request.cookies.get(CSRF_COOKIE_NAME) or "").strip()
    csrf_header = (request.headers.get(CSRF_HEADER_NAME) or "").strip()
    if not csrf_cookie or not csrf_header or not hmac.compare_digest(csrf_cookie, csrf_header):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="CSRF token missing or invalid",
        )

    origin = (request.headers.get("origin") or "").strip()
    if origin:
        allowed = {o.strip().rstrip("/") for o in settings.cors_origins.split(",") if o.strip()}
        if settings.app_base_url:
            allowed.add(settings.app_base_url.strip().rstrip("/"))
        if origin.rstrip("/") not in allowed:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Cross-origin mutation rejected",
            )
