"""Integrations routes: Service Account & read-only OAuth connection for GSC and GA4."""

from __future__ import annotations

import hashlib
import hmac
import json
import time
from datetime import datetime
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from services.api.app.auth import (
    AuthUser,
    MemberRole,
    get_current_user,
    has_client_access,
    require_roles,
)
from services.api.app.config import settings
from services.api.app.crypto import encrypt_credentials, get_encryption_key
from services.api.app.db import get_db
from services.api.app.google_client import (
    GOOGLE_READONLY_SCOPES,
    TESTING_MODE_EXPIRE_NOTE,
    GoogleAPIClient,
    GoogleCredentialProvider,
    GoogleIntegrationError,
    GoogleNotConfiguredError,
    GooglePermissionDeniedError,
    GoogleReconnectRequiredError,
    load_env_service_account,
    parse_service_account_json,
)
from services.api.app.logging import get_logger
from services.api.app.search_analytics import (
    archive_synthetic_search_rows,
    seed_demo_client_search_data,
    sync_client_google_data,
)
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

logger = get_logger(__name__)

router = APIRouter(prefix="/clients/{client_id}/integrations", tags=["integrations"])


class ServiceAccountConnectRequest(BaseModel):
    use_env: bool = False
    service_account_json: str | None = None
    providers: list[str] = Field(default_factory=lambda: ["gsc", "ga4"])


class OAuthCallbackRequest(BaseModel):
    provider: str = "all"  # "gsc" | "ga4" | "all"
    auth_code: str
    redirect_uri: str | None = None
    state: str | None = None


class SelectPropertyRequest(BaseModel):
    provider: str  # "gsc" | "ga4"
    account_ref: str
    account_label: str | None = None
    run_backfill: bool = True
    backfill_days: int = Field(default=90, ge=1, le=365)


def _sign_oauth_state(client_id: UUID, user_id: UUID) -> str:
    exp = int(time.time()) + 900
    payload = f"{client_id}:{user_id}:{exp}"
    sig = hmac.new(get_encryption_key(), payload.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"{payload}:{sig}"


def _verify_oauth_state(state: str, client_id: UUID) -> bool:
    parts = state.split(":")
    if len(parts) != 4:
        return False
    cid_s, uid_s, exp_s, sig = parts
    if cid_s != str(client_id):
        return False
    try:
        if int(exp_s) < int(time.time()):
            return False
    except ValueError:
        return False
    expected = hmac.new(
        get_encryption_key(), f"{cid_s}:{uid_s}:{exp_s}".encode(), hashlib.sha256
    ).hexdigest()
    return hmac.compare_digest(expected, sig)


def _validate_providers(providers: list[str]) -> list[str]:
    cleaned = [p.strip().lower() for p in providers if p.strip()]
    if not cleaned or any(p not in ("gsc", "ga4") for p in cleaned):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Providers must be a subset of ['gsc', 'ga4'].",
        )
    return cleaned


@router.get("/status")
async def get_integrations_status(
    client_id: UUID,
    user: Annotated[AuthUser, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> list[dict[str, Any]]:
    """Retrieve GSC & GA4 connection health, auth status, last sync, and errors."""
    if not await has_client_access(user, client_id, db):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")

    rows = (
        await db.execute(
            text("""
                SELECT provider, account_ref, account_label, status, auth_mode, auth_status,
                       service_account_email, token_expires_at, last_synced_at, sync_status,
                       sync_error, is_synthetic
                FROM integrations
                WHERE client_id = CAST(:cid AS uuid) AND provider IN ('gsc', 'ga4')
                ORDER BY provider ASC
            """),
            {"cid": str(client_id)},
        )
    ).fetchall()
    by_prov = {str(r[0]): r for r in rows}

    env_sa_email: str | None = None
    try:
        sa = load_env_service_account()
        env_sa_email = str(sa["client_email"]) if sa else None
    except GoogleIntegrationError:
        env_sa_email = None

    oauth_configured = bool(
        (settings.google_oauth_client_id or "").strip()
        and (settings.google_oauth_client_secret or "").strip()
    )

    out: list[dict[str, Any]] = []
    for prov in ("gsc", "ga4"):
        r = by_prov.get(prov)
        if r is None:
            out.append(
                {
                    "provider": prov,
                    "account_ref": None,
                    "account_label": None,
                    "status": "disconnected",
                    "auth_mode": "service_account" if env_sa_email else "oauth",
                    "auth_status": "disconnected",
                    "service_account_email": env_sa_email,
                    "env_service_account_available": env_sa_email is not None,
                    "oauth_configured": oauth_configured,
                    "token_expires_at": None,
                    "last_synced_at": None,
                    "sync_status": "idle",
                    "sync_error": None,
                    "is_synthetic": False,
                    "testing_mode_note": TESTING_MODE_EXPIRE_NOTE,
                }
            )
            continue

        out.append(
            {
                "provider": str(r[0]),
                "account_ref": str(r[1]) if r[1] else None,
                "account_label": str(r[2]) if r[2] else None,
                "status": str(r[3] or "disconnected"),
                "auth_mode": str(r[4] or "oauth"),
                "auth_status": str(r[5] or "disconnected"),
                "service_account_email": str(r[6]) if r[6] else env_sa_email,
                "env_service_account_available": env_sa_email is not None,
                "oauth_configured": oauth_configured,
                "token_expires_at": r[7].isoformat() if r[7] else None,
                "last_synced_at": r[8].isoformat() if r[8] else None,
                "sync_status": str(r[9] or "idle"),
                "sync_error": str(r[10]) if r[10] else None,
                "is_synthetic": bool(r[11]),
                "testing_mode_note": TESTING_MODE_EXPIRE_NOTE,
            }
        )
    return out


@router.post("/service-account", status_code=status.HTTP_200_OK)
async def connect_service_account(
    client_id: UUID,
    body: ServiceAccountConnectRequest,
    user: Annotated[AuthUser, Depends(require_roles(MemberRole.OWNER, MemberRole.ADMIN, MemberRole.STRATEGIST))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    """Connect GSC and/or GA4 using Service Account JSON (encrypted or server env)."""
    if not await has_client_access(user, client_id, db):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")

    provs = _validate_providers(body.providers)
    try:
        if body.use_env:
            sa_info = load_env_service_account()
            if sa_info is None:
                raise GoogleNotConfiguredError(
                    "GOOGLE_SERVICE_ACCOUNT_JSON or GOOGLE_SERVICE_ACCOUNT_JSON_PATH is not configured."
                )
            enc_tokens = b""
        else:
            if not (body.service_account_json or "").strip():
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Provide service_account_json or set use_env=true.",
                )
            sa_info = parse_service_account_json(body.service_account_json or "")
            enc_tokens = encrypt_credentials(sa_info)
    except GoogleIntegrationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    sa_email = str(sa_info["client_email"])
    archived = await archive_synthetic_search_rows(
        db, client_id, reason="Soft-archived synthetic search rows upon connecting Google Service Account"
    )

    for prov in provs:
        await db.execute(
            text("""
                INSERT INTO integrations (
                    client_id, provider, tokens_enc, status, auth_mode, auth_status,
                    service_account_email, sync_status, sync_error, is_synthetic
                )
                VALUES (
                    CAST(:cid AS uuid), :prov, :tokens, 'active', 'service_account', 'connected',
                    :email, 'idle', NULL, false
                )
                ON CONFLICT (client_id, provider) DO UPDATE SET
                    tokens_enc = EXCLUDED.tokens_enc,
                    status = 'active',
                    auth_mode = 'service_account',
                    auth_status = 'connected',
                    service_account_email = EXCLUDED.service_account_email,
                    sync_status = 'idle',
                    sync_error = NULL,
                    is_synthetic = false
            """),
            {
                "cid": str(client_id),
                "prov": prov,
                "tokens": enc_tokens if enc_tokens else None,
                "email": sa_email,
            },
        )
    await db.commit()

    logger.info(
        "google_service_account_connected",
        client_id=str(client_id),
        providers=provs,
        service_account_email=sa_email,
    )
    return {
        "status": "connected",
        "auth_mode": "service_account",
        "service_account_email": sa_email,
        "providers": provs,
        "archived_synthetic": archived,
        "instructions": (
            f"Grant Viewer / Restricted User access to {sa_email} in Google Search Console "
            "and Google Analytics 4, then pick your property below."
        ),
    }


@router.get("/oauth/start")
async def oauth_start(
    client_id: UUID,
    redirect_uri: str | None = Query(None),
    user: AuthUser = Depends(require_roles(MemberRole.OWNER, MemberRole.ADMIN, MemberRole.STRATEGIST)),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Generate a Google OAuth 2.0 consent URL strictly with read-only GSC & GA4 scopes."""
    if not await has_client_access(user, client_id, db):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")

    state = _sign_oauth_state(client_id, user.id)
    try:
        url = GoogleCredentialProvider.build_oauth_authorize_url(state=state, redirect_uri=redirect_uri)
    except GoogleNotConfiguredError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    return {
        "authorize_url": url,
        "state": state,
        "scopes": list(GOOGLE_READONLY_SCOPES),
        "testing_mode_note": TESTING_MODE_EXPIRE_NOTE,
    }


@router.post("/oauth/callback", status_code=status.HTTP_200_OK)
async def oauth_callback(
    client_id: UUID,
    body: OAuthCallbackRequest,
    user: Annotated[AuthUser, Depends(require_roles(MemberRole.OWNER, MemberRole.ADMIN, MemberRole.STRATEGIST))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    """Exchange Google OAuth authorization code for encrypted read-only tokens."""
    if not await has_client_access(user, client_id, db):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")

    if body.state and not _verify_oauth_state(body.state, client_id):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid or expired OAuth state.")

    provs = ["gsc", "ga4"] if body.provider == "all" else _validate_providers([body.provider])
    provider = GoogleCredentialProvider()
    try:
        token_payload = await provider.exchange_oauth_code(
            code=body.auth_code, redirect_uri=body.redirect_uri
        )
    except GoogleIntegrationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    enc_tokens = encrypt_credentials(token_payload)
    exp_dt = datetime.fromisoformat(str(token_payload["expires_at"]))
    archived = await archive_synthetic_search_rows(
        db, client_id, reason="Soft-archived synthetic search rows upon connecting Google OAuth"
    )

    for prov in provs:
        await db.execute(
            text("""
                INSERT INTO integrations (
                    client_id, provider, tokens_enc, status, auth_mode, auth_status,
                    token_expires_at, sync_status, sync_error, is_synthetic
                )
                VALUES (
                    CAST(:cid AS uuid), :prov, :tokens, 'active', 'oauth', 'connected',
                    :exp, 'idle', NULL, false
                )
                ON CONFLICT (client_id, provider) DO UPDATE SET
                    tokens_enc = EXCLUDED.tokens_enc,
                    status = 'active',
                    auth_mode = 'oauth',
                    auth_status = 'connected',
                    token_expires_at = EXCLUDED.token_expires_at,
                    sync_status = 'idle',
                    sync_error = NULL,
                    is_synthetic = false
            """),
            {"cid": str(client_id), "prov": prov, "tokens": enc_tokens, "exp": exp_dt},
        )
    await db.commit()

    logger.info("google_oauth_connected", client_id=str(client_id), providers=provs)
    return {
        "status": "connected",
        "auth_mode": "oauth",
        "providers": provs,
        "scopes": token_payload["scopes"],
        "archived_synthetic": archived,
        "testing_mode_note": TESTING_MODE_EXPIRE_NOTE,
    }


@router.get("/properties")
async def list_accessible_google_properties(
    client_id: UUID,
    provider: str = Query("all"),
    user: AuthUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """List accessible GSC sites and GA4 properties using the client's Google credentials."""
    if not await has_client_access(user, client_id, db):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")

    targets = ["gsc", "ga4"] if provider == "all" else _validate_providers([provider])
    cred_provider = GoogleCredentialProvider()
    api_client = GoogleAPIClient()

    gsc_props: list[dict[str, str]] = []
    ga4_props: list[dict[str, str]] = []
    gsc_error: str | None = None
    ga4_error: str | None = None

    if "gsc" in targets:
        try:
            creds = await cred_provider.get_credentials(db, client_id=client_id, provider="gsc")
            gsc_props = await api_client.list_gsc_properties(creds.access_token)
        except GoogleReconnectRequiredError as exc:
            gsc_error = str(exc)
            await db.commit()
        except GooglePermissionDeniedError as exc:
            gsc_error = str(exc)
            await cred_provider.mark_permission_denied(db, client_id=client_id, provider="gsc", reason=gsc_error)
            await db.commit()
        except GoogleIntegrationError as exc:
            gsc_error = str(exc)

    if "ga4" in targets:
        try:
            creds = await cred_provider.get_credentials(db, client_id=client_id, provider="ga4")
            ga4_props = await api_client.list_ga4_properties(creds.access_token)
        except GoogleReconnectRequiredError as exc:
            ga4_error = str(exc)
            await db.commit()
        except GooglePermissionDeniedError as exc:
            ga4_error = str(exc)
            await cred_provider.mark_permission_denied(db, client_id=client_id, provider="ga4", reason=ga4_error)
            await db.commit()
        except GoogleIntegrationError as exc:
            ga4_error = str(exc)

    return {
        "gsc_properties": gsc_props,
        "ga4_properties": ga4_props,
        "gsc_error": gsc_error,
        "ga4_error": ga4_error,
    }


@router.post("/select-property", status_code=status.HTTP_200_OK)
async def select_google_property(
    client_id: UUID,
    body: SelectPropertyRequest,
    user: Annotated[AuthUser, Depends(require_roles(MemberRole.OWNER, MemberRole.ADMIN, MemberRole.STRATEGIST))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    """Save chosen GSC siteUrl or GA4 property_id into ``integrations.account_ref`` and optionally backfill."""
    if not await has_client_access(user, client_id, db):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")

    prov = body.provider.strip().lower()
    if prov not in ("gsc", "ga4"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Unsupported provider.")
    acc_ref = body.account_ref.strip()
    if not acc_ref:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="account_ref is required.")

    # Ensure credential exists before binding property
    cred_provider = GoogleCredentialProvider()
    try:
        creds = await cred_provider.get_credentials(db, client_id=client_id, provider=prov)
    except GoogleIntegrationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    label = (body.account_label or acc_ref).strip()
    await db.execute(
        text("""
            INSERT INTO integrations (
                client_id, provider, account_ref, account_label, status, auth_mode,
                auth_status, service_account_email, sync_status, is_synthetic
            )
            VALUES (
                CAST(:cid AS uuid), :prov, :ref, :lbl, 'active', :mode,
                'connected', :sa_email, 'idle', false
            )
            ON CONFLICT (client_id, provider) DO UPDATE SET
                account_ref = EXCLUDED.account_ref,
                account_label = EXCLUDED.account_label,
                status = 'active',
                auth_status = 'connected',
                auth_mode = COALESCE(NULLIF(integrations.auth_mode, 'demo'), EXCLUDED.auth_mode),
                service_account_email = COALESCE(integrations.service_account_email, EXCLUDED.service_account_email),
                sync_error = NULL,
                is_synthetic = false
        """),
        {
            "cid": str(client_id),
            "prov": prov,
            "ref": acc_ref,
            "lbl": label,
            "mode": creds.auth_mode,
            "sa_email": creds.service_account_email,
        },
    )
    archived = await archive_synthetic_search_rows(
        db, client_id, reason=f"Soft-archived synthetic search rows upon selecting {prov.upper()} property"
    )

    sync_receipt: dict[str, Any] | None = None
    if body.run_backfill:
        sync_receipt = await sync_client_google_data(
            db,
            client_id,
            days=body.backfill_days,
            providers=(prov,),
            actor_user_id=user.id,
        )

    await db.commit()
    return {
        "status": "selected",
        "provider": prov,
        "account_ref": acc_ref,
        "account_label": label,
        "auth_mode": creds.auth_mode,
        "archived_synthetic": archived,
        "backfill": sync_receipt,
    }


@router.post("/archive-synthetic", status_code=status.HTTP_200_OK)
async def archive_synthetic_endpoint(
    client_id: UUID,
    user: Annotated[AuthUser, Depends(require_roles(MemberRole.OWNER, MemberRole.ADMIN, MemberRole.STRATEGIST))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    """Soft-archive synthetic search telemetry on a non-demo website and emit a receipt."""
    if not await has_client_access(user, client_id, db):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")
    result = await archive_synthetic_search_rows(db, client_id)
    await db.commit()
    return {"status": "ok", **result}


@router.delete("/{provider}", status_code=status.HTTP_200_OK)
async def disconnect_google_provider(
    client_id: UUID,
    provider: str,
    user: Annotated[AuthUser, Depends(require_roles(MemberRole.OWNER, MemberRole.ADMIN, MemberRole.STRATEGIST))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, str]:
    """Disconnect a GSC or GA4 integration and clear stored encrypted secrets."""
    if not await has_client_access(user, client_id, db):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")
    prov = provider.strip().lower()
    if prov not in ("gsc", "ga4"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Unsupported provider.")

    await db.execute(
        text("""
            UPDATE integrations
            SET status = 'disconnected',
                auth_status = 'disconnected',
                sync_status = 'idle',
                sync_error = NULL,
                account_ref = NULL,
                account_label = NULL,
                tokens_enc = NULL,
                token_expires_at = NULL,
                is_synthetic = false
            WHERE client_id = CAST(:cid AS uuid) AND provider = :prov
        """),
        {"cid": str(client_id), "prov": prov},
    )
    await db.commit()
    return {"status": "disconnected", "provider": prov}


@router.post("/connect-demo")
async def connect_demo_integrations(
    client_id: UUID,
    user: Annotated[AuthUser, Depends(require_roles(MemberRole.OWNER, MemberRole.ADMIN, MemberRole.STRATEGIST))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    """Enable synthetic demo GSC and GA4 telemetry strictly on ``is_demo = true`` websites."""
    if not await has_client_access(user, client_id, db):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")

    c_row = (
        await db.execute(
            text("SELECT is_demo FROM clients WHERE id = CAST(:cid AS uuid)"),
            {"cid": str(client_id)},
        )
    ).first()
    if c_row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Website not found.")
    if not bool(c_row[0]):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Demo GSC/GA4 seeding is allowed only on demo websites (is_demo=true). Connect real Google credentials instead.",
        )

    for prov in ("gsc", "ga4"):
        await db.execute(
            text("""
                INSERT INTO integrations (
                    client_id, provider, account_ref, account_label, tokens_enc,
                    status, auth_mode, auth_status, sync_status, is_synthetic
                )
                VALUES (
                    CAST(:cid AS uuid), :prov, :acc, :lbl, 'demo_token'::bytea,
                    'active', 'demo', 'connected', 'idle', true
                )
                ON CONFLICT (client_id, provider) DO UPDATE SET
                    status = 'active',
                    auth_mode = 'demo',
                    auth_status = 'connected',
                    is_synthetic = true
            """),
            {
                "cid": str(client_id),
                "prov": prov,
                "acc": f"demo_{prov}_property",
                "lbl": f"Demo {prov.upper()} Property (Synthetic)",
            },
        )

    sync_result = await seed_demo_client_search_data(db, client_id=client_id, days=14)
    await db.commit()
    return {"status": "connected", "details": sync_result}


def _receipt_payload(client_id: UUID, res: dict[str, Any]) -> dict[str, Any]:
    return {
        "client_id": str(client_id),
        "window": f"{res.get('date_from')} to {res.get('date_to')} ({res.get('synced_days')} days)",
        "rows": {
            "gsc_daily": res.get("gsc_daily_rows", 0),
            "gsc_query_daily": res.get("gsc_query_rows", 0),
            "ga4_daily": res.get("ga4_rows", 0),
        },
        "api_calls_made": res.get("api_calls_made", 0),
        "is_synthetic": bool(res.get("is_synthetic", False)),
        "errors": res.get("errors", []),
    }


def build_sync_receipt(client_id: UUID, res: dict[str, Any]) -> dict[str, Any]:
    return _receipt_payload(client_id, res)


# Helper re-export kept clean for tests needing json sanity check
__all__ = [
    "OAuthCallbackRequest",
    "SelectPropertyRequest",
    "ServiceAccountConnectRequest",
    "build_sync_receipt",
    "json",
    "router",
]
