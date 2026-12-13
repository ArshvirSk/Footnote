"""JWT authentication and authorization for FastAPI.

Verifies Supabase JWTs, extracts user identity and role,
and provides dependency injection for protected routes.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from enum import StrEnum
from typing import Annotated, Any
from uuid import UUID

import jwt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jwt import PyJWTError
from pydantic import BaseModel
from services.api.app.auth_security import (
    ACCESS_COOKIE_NAME,
    validate_csrf_for_cookie_request,
)
from services.api.app.config import settings
from services.api.app.db import get_db
from services.api.app.logging import get_logger
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

logger = get_logger(__name__)

bearer_scheme = HTTPBearer(auto_error=False)


class MemberRole(StrEnum):
    """Maps to member_role_t in the database."""

    OWNER = "owner"
    ADMIN = "admin"
    STRATEGIST = "strategist"
    EDITOR = "editor"
    CLIENT_APPROVER = "client_approver"
    CLIENT_VIEWER = "client_viewer"


# Roles that can access /ops routes
OPS_ROLES = {MemberRole.OWNER, MemberRole.ADMIN, MemberRole.STRATEGIST, MemberRole.EDITOR}

# Roles that can access /portal routes
PORTAL_ROLES = {MemberRole.CLIENT_APPROVER, MemberRole.CLIENT_VIEWER}

# All internal roles (not client-scoped)
INTERNAL_ROLES = {MemberRole.OWNER, MemberRole.ADMIN, MemberRole.STRATEGIST, MemberRole.EDITOR}


class AuthUser(BaseModel):
    """Authenticated user context extracted from JWT + database lookup."""

    user_id: UUID
    email: str
    full_name: str | None = None
    email_verified: bool = False
    org_id: UUID | None = None
    role: MemberRole | None = None
    client_ids: list[UUID] = []

    @property
    def id(self) -> UUID:
        return self.user_id


async def _decode_jwt(token: str) -> dict[str, str | int | bool]:
    """Decode and verify a Supabase/Footnote JWT."""
    try:
        payload: dict[str, str | int | bool] = jwt.decode(
            token,
            settings.supabase_jwt_secret,
            algorithms=["HS256"],
            options={"verify_aud": False},
        )
        return payload
    except PyJWTError as exc:
        logger.warning("jwt_decode_failed", error=str(exc))
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
        ) from exc


async def _get_user_auth_meta(
    user_id: UUID, db: AsyncSession
) -> tuple[int | None, bool, str | None]:
    """Read session_version, email_verified, and full_name from auth.users."""
    res = await db.execute(
        text(
            """
            SELECT session_version, email_verified, full_name
            FROM auth.users
            WHERE id = :uid
            LIMIT 1
            """
        ),
        {"uid": str(user_id)},
    )
    row = res.first()
    if row is None:
        return None, False, None
    return (
        int(row.session_version) if row.session_version is not None else 1,
        bool(row.email_verified),
        str(row.full_name) if row.full_name else None,
    )


async def _get_user_context(
    user_id: UUID, db: AsyncSession
) -> tuple[UUID | None, MemberRole | None, list[UUID]]:
    """Look up org membership and client access for a user."""
    # Check org_members first (internal roles)
    result = await db.execute(
        text("SELECT org_id, role FROM org_members WHERE user_id = :uid LIMIT 1"),
        {"uid": str(user_id)},
    )
    row = result.first()
    if row:
        return row.org_id, MemberRole(row.role), []

    # Check client_members (portal roles)
    result = await db.execute(
        text("SELECT client_id, role FROM client_members WHERE user_id = :uid"),
        {"uid": str(user_id)},
    )
    rows = result.all()
    if rows:
        client_ids = [r.client_id for r in rows]
        role = MemberRole(rows[0].role)
        return None, role, client_ids

    return None, None, []


async def get_current_user(
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)] = None,
) -> AuthUser:
    """FastAPI dependency: extract and validate the current user from Bearer JWT or httpOnly cookie.

    Enforces CSRF on cookie-authenticated state-changing requests, verifies session_version
    for instant logout-everywhere invalidation, and sets PostgreSQL RLS session context.
    """
    raw_token: str | None = None
    via_cookie = False

    if credentials is not None and credentials.credentials:
        raw_token = credentials.credentials
    else:
        cookie_token = request.cookies.get(ACCESS_COOKIE_NAME)
        if cookie_token:
            raw_token = cookie_token
            via_cookie = True

    if not raw_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing authorization credentials",
        )

    if via_cookie:
        validate_csrf_for_cookie_request(request)

    payload = await _decode_jwt(raw_token)
    sub = payload.get("sub")
    if not sub or not isinstance(sub, str):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token: missing sub claim",
        )

    try:
        user_id = UUID(sub)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token: malformed sub claim",
        ) from exc

    email = str(payload.get("email", ""))

    # Verify session_version against auth.users when token carries `sv`
    db_sv, email_verified, full_name = await _get_user_auth_meta(user_id, db)
    token_sv = payload.get("sv")
    if token_sv is not None and (db_sv is None or int(token_sv) != db_sv):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session revoked or expired",
        )

    # Set the JWT claim for RLS. set_config(..., is_local=true) == SET LOCAL,
    # but accepts a bind parameter (SET does not).
    await db.execute(
        text("SELECT set_config('request.jwt.claim.sub', :uid, true)"),
        {"uid": str(user_id)},
    )
    if settings.rls_enforce_non_bypass_role:
        await db.execute(text("SET LOCAL ROLE footnote_app"))

    org_id, role, client_ids = await _get_user_context(user_id, db)

    return AuthUser(
        user_id=user_id,
        email=email,
        full_name=full_name,
        email_verified=email_verified,
        org_id=org_id,
        role=role,
        client_ids=client_ids,
    )


def require_roles(*roles: MemberRole) -> Callable[..., Awaitable[AuthUser]]:
    """Dependency factory: ensure the user has one of the given roles."""

    async def _check(user: Annotated[AuthUser, Depends(get_current_user)]) -> AuthUser:
        if user.role not in roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Role {user.role} not permitted; requires one of {[r.value for r in roles]}",
            )
        return user

    return _check


def require_ops_role() -> Callable[..., Awaitable[AuthUser]]:
    """Dependency: user must have an ops-console role."""
    return require_roles(*OPS_ROLES)


def require_portal_role() -> Callable[..., Awaitable[AuthUser]]:
    """Dependency: user must have a portal role."""
    return require_roles(*PORTAL_ROLES)


async def has_client_access(first: Any, second: Any, db: AsyncSession) -> bool:
    """Check if the user can access a specific client. Used for API-level checks
    on top of RLS (defense in depth). Accepts either (user, client_id, db) or (client_id, user, db)."""
    if isinstance(first, AuthUser):
        user: AuthUser = first
        client_id = second
    else:
        client_id = first
        user = second

    if hasattr(user, "role") and user.role in INTERNAL_ROLES and user.org_id:
        result = await db.execute(
            text("SELECT 1 FROM clients WHERE id = :cid AND org_id = :oid"),
            {"cid": str(client_id), "oid": str(user.org_id)},
        )
        allowed = result.first() is not None
        if not allowed:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")
        return True

    cid_uuid = UUID(str(client_id)) if not isinstance(client_id, UUID) else client_id
    allowed = hasattr(user, "client_ids") and cid_uuid in user.client_ids
    if not allowed:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")
    return True
