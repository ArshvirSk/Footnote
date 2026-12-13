"""Google Search Console & GA4 credential provider and quota-aware REST client.

Supports two credential modes without committing any keys into the repo:
  (a) Service Account (priority): JSON loaded from per-integration encrypted secret,
      ``GOOGLE_SERVICE_ACCOUNT_JSON`` env var, or ``GOOGLE_SERVICE_ACCOUNT_JSON_PATH`` file.
      Requires the service account email to be added to the GSC and GA4 properties.
  (b) OAuth 2.0 (secondary): strict read-only scopes (``webmasters.readonly`` and
      ``analytics.readonly``) with AES-256-GCM encrypted token storage in
      ``integrations.tokens_enc`` and automatic access-token refresh. Apps in Google
      "Testing" publishing status expire OAuth refresh tokens after 7 days.
"""

from __future__ import annotations

import asyncio
import base64
import json
import random
import re
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlencode
from uuid import UUID

import httpx
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from services.api.app.config import settings
from services.api.app.crypto import decrypt_credentials, encrypt_credentials
from services.api.app.logging import get_logger
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

logger = get_logger(__name__)

GSC_READONLY_SCOPE = "https://www.googleapis.com/auth/webmasters.readonly"
GA4_READONLY_SCOPE = "https://www.googleapis.com/auth/analytics.readonly"
GOOGLE_READONLY_SCOPES: tuple[str, ...] = (GSC_READONLY_SCOPE, GA4_READONLY_SCOPE)

GOOGLE_OAUTH_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_OAUTH_TOKEN_URL = "https://oauth2.googleapis.com/token"
GSC_SITES_URL = "https://www.googleapis.com/webmasters/v3/sites"
GA4_ACCOUNT_SUMMARIES_URL = "https://analyticsadmin.googleapis.com/v1beta/accountSummaries"
GA4_DATA_BASE_URL = "https://analyticsdata.googleapis.com/v1beta"

TESTING_MODE_EXPIRE_NOTE = (
    "Apps in Google OAuth 'Testing' mode expire refresh tokens after 7 days; "
    "publish the consent screen or connect via a Service Account for unattended daily sync."
)


class GoogleIntegrationError(Exception):
    """Base error for Google Search Console / GA4 integration failures."""


class GoogleNotConfiguredError(GoogleIntegrationError):
    """No valid Google Service Account or OAuth credential is configured."""


class GoogleReconnectRequiredError(GoogleIntegrationError):
    """OAuth token is expired/revoked and requires manual user Reconnect."""


class GooglePermissionDeniedError(GoogleIntegrationError):
    """Google returned 403 Permission Denied for the selected property."""


class GoogleQuotaExceededError(GoogleIntegrationError):
    """Google API rate limit / quota persisted after maximum retries."""


class GoogleApiNotEnabledError(GoogleIntegrationError):
    """Google returned SERVICE_DISABLED / API not enabled on the GCP project."""

    def __init__(
        self,
        message: str,
        *,
        activation_url: str | None = None,
        service_name: str | None = None,
    ) -> None:
        super().__init__(message)
        self.activation_url = activation_url
        self.service_name = service_name


class GooglePropertyNotFoundError(GoogleIntegrationError):
    """Google returned 404 for the requested property."""


class GoogleBadRequestError(GoogleIntegrationError):
    """Google returned 400 (e.g. invalid property ID format)."""


GA4_DATA_ENABLE_URL = "https://console.cloud.google.com/apis/library/analyticsdata.googleapis.com"
GA4_ADMIN_ENABLE_URL = "https://console.cloud.google.com/apis/library/analyticsadmin.googleapis.com"


def validate_ga4_property_id_format(raw_id: str) -> tuple[bool, str, dict[str, Any] | None]:
    """Validate and normalize a GA4 property ID (`123456789` -> `properties/123456789`).

    Rejects `G-...` Measurement IDs, `UA-...` sunset Universal Analytics IDs, and non-numeric strings.
    Returns ``(is_valid, normalized_id, diagnostic_dict_or_none)``.
    """
    cleaned = raw_id.strip()
    upper = cleaned.upper()
    if upper.startswith("G-"):
        return (
            False,
            cleaned,
            {
                "code": "wrong_id_format",
                "title": "Wrong GA4 ID format (Measurement ID given instead of Property ID)",
                "reason": (
                    f"'{cleaned}' is a GA4 Measurement ID (G-...), which is only used for website tagging. "
                    "The GA4 Data API requires the numeric Property ID (for example: properties/123456789 or 123456789)."
                ),
                "fix_steps": [
                    "In Google Analytics 4, open Admin -> Property Settings -> Property Details.",
                    "Copy the numeric PROPERTY ID from the top-right (digits only, without 'G-').",
                    "Paste the numeric ID or 'properties/<digits>' in Footnote.",
                ],
                "action_url": None,
                "secondary_url": None,
                "service_account_email": None,
            },
        )
    if upper.startswith("UA-"):
        return (
            False,
            cleaned,
            {
                "code": "no_ga4_property_found",
                "title": "Legacy Universal Analytics (UA-) ID not supported",
                "reason": (
                    f"'{cleaned}' is a legacy Universal Analytics ID. Universal Analytics was sunset and "
                    "cannot be queried via the GA4 Data API."
                ),
                "fix_steps": [
                    "Create or open a Google Analytics 4 (GA4) property in Google Analytics.",
                    "Use its numeric GA4 Property ID (e.g. properties/123456789).",
                ],
                "action_url": None,
                "secondary_url": None,
                "service_account_email": None,
            },
        )

    num_part = cleaned.removeprefix("properties/")
    if not re.fullmatch(r"\d{5,15}", num_part):
        return (
            False,
            cleaned,
            {
                "code": "wrong_id_format",
                "title": "Wrong GA4 property ID format",
                "reason": (
                    f"'{cleaned}' is not a valid GA4 Property ID. Expected a numeric Property ID "
                    "(e.g. 123456789 or properties/123456789), not a G- Measurement ID or domain."
                ),
                "fix_steps": [
                    "Open GA4 Admin -> Property Settings -> Property Details and copy the numeric Property ID.",
                ],
                "action_url": None,
                "secondary_url": None,
                "service_account_email": None,
            },
        )
    return True, f"properties/{num_part}", None


def classify_ga4_error(
    exc: Exception,
    *,
    property_id: str | None = None,
    service_account_email: str | None = None,
    auth_mode: str | None = None,
) -> dict[str, Any]:
    """Map a GA4 Google API exception into an exact, user-actionable diagnostic payload."""
    msg = str(exc)
    lower = msg.lower()
    sa_note = service_account_email or "your Google Cloud service account email"

    if isinstance(exc, GoogleApiNotEnabledError) or "service_disabled" in lower or "has not been used" in lower:
        act_url = getattr(exc, "activation_url", None) or GA4_DATA_ENABLE_URL
        svc_name = getattr(exc, "service_name", None) or "analyticsdata.googleapis.com"
        return {
            "code": "api_not_enabled",
            "title": "Google Analytics API not enabled",
            "reason": f"Google rejected the call because '{svc_name}' is not enabled on the Google Cloud project.",
            "fix_steps": [
                "Open Google Cloud Console and enable both Google Analytics Admin API and Google Analytics Data API.",
                "Wait 1-2 minutes after enabling, then click 'Test GA4 Access'.",
            ],
            "action_url": act_url,
            "secondary_url": GA4_ADMIN_ENABLE_URL if act_url != GA4_ADMIN_ENABLE_URL else GA4_DATA_ENABLE_URL,
            "service_account_email": service_account_email,
        }

    if isinstance(exc, GoogleReconnectRequiredError):
        return {
            "code": "reconnect_required",
            "title": "Google OAuth reconnect required",
            "reason": msg,
            "fix_steps": [
                "Switch to the OAuth 2.0 tab and click 'Reconnect Google OAuth' (or use Service Account mode).",
            ],
            "action_url": None,
            "secondary_url": None,
            "service_account_email": service_account_email,
        }

    if isinstance(exc, GoogleNotConfiguredError):
        return {
            "code": "not_configured",
            "title": "Google credentials not configured",
            "reason": msg,
            "fix_steps": [
                "Connect a Service Account JSON or authorize read-only Google OAuth first.",
            ],
            "action_url": None,
            "secondary_url": None,
            "service_account_email": service_account_email,
        }

    if isinstance(exc, GooglePermissionDeniedError) or "403" in lower or "permission" in lower:
        steps = (
            [
                "Open Google Analytics 4 -> Admin -> Property Access Management -> '+' -> Add users.",
                f"Add {sa_note} with the Viewer role (uncheck 'Notify new users by email').",
                "If this Service Account was created today, allow 1-4 hours for Google's directory to propagate.",
            ]
            if auth_mode != "oauth"
            else [
                "Verify the authorized Google user has at least the Viewer role under GA4 Admin -> Property Access Management.",
            ]
        )
        return {
            "code": "permission_denied",
            "title": "GA4 property permission denied",
            "reason": (
                f"Google returned 403 Permission Denied"
                f"{f' for {property_id}' if property_id else ''}: "
                f"{msg}"
            ),
            "fix_steps": steps,
            "action_url": None,
            "secondary_url": None,
            "service_account_email": service_account_email,
        }

    if property_id:
        valid_fmt, _, fmt_diag = validate_ga4_property_id_format(property_id)
        if not valid_fmt and fmt_diag is not None:
            return fmt_diag

    if "g-" in lower or "measurement" in lower or "property id" in lower or "invalid argument" in lower or isinstance(exc, GoogleBadRequestError):
        return {
            "code": "wrong_id_format",
            "title": "Wrong GA4 ID format (numeric Property ID required)",
            "reason": f"Google rejected the GA4 property identifier{f' ({property_id})' if property_id else ''}: {msg}",
            "fix_steps": [
                "GA4 Data API requires the numeric Property ID (e.g. properties/123456789), NOT a G-XXXXXXXXXX Measurement ID.",
                "Find the numeric Property ID under GA4 Admin -> Property Settings -> Property Details.",
            ],
            "action_url": None,
            "secondary_url": None,
            "service_account_email": service_account_email,
        }

    if isinstance(exc, GooglePropertyNotFoundError) or "not found" in lower or "404" in lower:
        return {
            "code": "no_ga4_property_found",
            "title": "No GA4 property found (Universal Analytics sunset)",
            "reason": (
                f"No GA4 property was found{f' for {property_id}' if property_id else ''}. "
                "Legacy Universal Analytics (UA-) properties were sunset and do not work with GA4 Data API."
            ),
            "fix_steps": [
                "Confirm the property is a GA4 property (not a sunset Universal Analytics UA- property).",
                f"Grant Viewer access to {sa_note} under GA4 Admin -> Property Access Management.",
            ],
            "action_url": None,
            "secondary_url": None,
            "service_account_email": service_account_email,
        }

    return {
        "code": "ga4_error",
        "title": "GA4 connection check failed",
        "reason": msg,
        "fix_steps": ["Check the error details above and click 'Test GA4 Access' again."],
        "action_url": None,
        "secondary_url": None,
        "service_account_email": service_account_email,
    }


@dataclass(slots=True)
class GoogleCredentials:
    auth_mode: str  # "service_account" | "oauth"
    access_token: str
    expires_at: datetime
    service_account_email: str | None = None
    scopes: tuple[str, ...] = GOOGLE_READONLY_SCOPES


def _b64url(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def validate_readonly_scopes(scopes: list[str] | tuple[str, ...] | str | None) -> tuple[str, ...]:
    """Ensure only strictly read-only GSC/GA4 scopes are accepted."""
    if not scopes:
        return GOOGLE_READONLY_SCOPES
    items = [s.strip() for s in (scopes.split() if isinstance(scopes, str) else scopes) if s.strip()]
    allowed = set(GOOGLE_READONLY_SCOPES)
    for sc in items:
        if sc not in allowed:
            raise GoogleIntegrationError(f"Unsupported non-readonly Google scope requested: {sc}")
    return tuple(items)


def parse_service_account_json(raw_json: str) -> dict[str, Any]:
    """Parse and validate a Google service account JSON payload without logging secrets."""
    try:
        data = json.loads(raw_json)
    except json.JSONDecodeError as exc:
        raise GoogleIntegrationError("Invalid Google service account JSON format.") from exc
    if not isinstance(data, dict):
        raise GoogleIntegrationError("Google service account JSON must be an object.")
    email = str(data.get("client_email") or "").strip()
    private_key = str(data.get("private_key") or "").strip()
    if not email or not private_key or "BEGIN" not in private_key:
        raise GoogleIntegrationError(
            "Service account JSON must include valid 'client_email' and PEM 'private_key'."
        )
    return {
        "auth_mode": "service_account",
        "type": str(data.get("type") or "service_account"),
        "client_email": email,
        "private_key": private_key,
        "token_uri": str(data.get("token_uri") or GOOGLE_OAUTH_TOKEN_URL),
    }


def load_env_service_account() -> dict[str, Any] | None:
    """Load service account JSON from GOOGLE_SERVICE_ACCOUNT_JSON or *_JSON_PATH env."""
    raw = (settings.google_service_account_json or "").strip()
    if raw:
        return parse_service_account_json(raw)
    path_str = (settings.google_service_account_json_path or "").strip()
    if path_str:
        path = Path(path_str)
        if not path.exists():
            raise GoogleNotConfiguredError(
                f"GOOGLE_SERVICE_ACCOUNT_JSON_PATH does not exist: {path_str}"
            )
        return parse_service_account_json(path.read_text(encoding="utf-8"))
    return None


def _sign_service_account_jwt(sa_info: dict[str, Any], scopes: tuple[str, ...]) -> str:
    """Create an RS256 signed JWT assertion for Google OAuth2 service account exchange."""
    now_ts = int(time.time())
    token_uri = str(sa_info.get("token_uri") or GOOGLE_OAUTH_TOKEN_URL)
    header = {"alg": "RS256", "typ": "JWT"}
    claims = {
        "iss": sa_info["client_email"],
        "scope": " ".join(scopes),
        "aud": token_uri,
        "iat": now_ts,
        "exp": now_ts + 3600,
    }
    signing_input = (
        f"{_b64url(json.dumps(header, separators=(',', ':')).encode('utf-8'))}."
        f"{_b64url(json.dumps(claims, separators=(',', ':')).encode('utf-8'))}"
    ).encode("ascii")

    key_obj = serialization.load_pem_private_key(
        sa_info["private_key"].encode("utf-8"),
        password=None,
    )
    if not isinstance(key_obj, rsa.RSAPrivateKey):
        raise GoogleIntegrationError("Service account private_key must be an RSA private key.")
    sig = key_obj.sign(signing_input, padding.PKCS1v15(), hashes.SHA256())
    return f"{signing_input.decode('ascii')}.{_b64url(sig)}"


class AsyncRateLimiter:
    """Quota-aware token bucket rate limiter supporting async tests without delays."""

    def __init__(self, rate_per_sec: float = 4.0) -> None:
        self.rate = max(0.5, float(rate_per_sec))
        self.min_interval = 1.0 / self.rate
        self._last_at = 0.0
        self._lock = asyncio.Lock()

    async def wait(self, sleeper: Callable[[float], Awaitable[None]] = asyncio.sleep) -> None:
        async with self._lock:
            now = time.monotonic()
            wait_s = self.min_interval - (now - self._last_at)
            if wait_s > 0:
                await sleeper(wait_s)
            self._last_at = time.monotonic()


class GoogleCredentialProvider:
    """Two-mode credential manager: (a) Service Account first, (b) Read-only OAuth second."""

    def __init__(
        self,
        http_client: httpx.AsyncClient | None = None,
        sleeper: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self._http = http_client
        self._sleeper = sleeper

    async def _post_token(self, token_uri: str, form_data: dict[str, str]) -> dict[str, Any]:
        if self._http is not None:
            resp = await self._http.post(token_uri, data=form_data)
            return self._parse_token_response(resp)
        async with httpx.AsyncClient(timeout=20.0) as client:
            resp = await client.post(token_uri, data=form_data)
            return self._parse_token_response(resp)

    @staticmethod
    def _parse_token_response(resp: httpx.Response) -> dict[str, Any]:
        try:
            body: dict[str, Any] = resp.json()
        except Exception:
            body = {"error_description": resp.text}
        if resp.status_code >= 400:
            err = str(body.get("error") or "")
            desc = str(body.get("error_description") or body.get("error") or f"HTTP {resp.status_code}")
            if err == "invalid_grant" or resp.status_code in (400, 401):
                raise GoogleReconnectRequiredError(
                    f"Google authorization expired or revoked ({desc}). {TESTING_MODE_EXPIRE_NOTE}"
                )
            raise GoogleIntegrationError(f"Google token request failed ({resp.status_code}): {desc}")
        return body

    @staticmethod
    def build_oauth_authorize_url(*, state: str, redirect_uri: str | None = None) -> str:
        """Construct Google OAuth 2.0 consent URL strictly with read-only scopes."""
        cid = (settings.google_oauth_client_id or "").strip()
        if not cid:
            raise GoogleNotConfiguredError(
                "GOOGLE_OAUTH_CLIENT_ID is not configured. Use Service Account mode or set OAuth env vars."
            )
        target_redirect = (redirect_uri or settings.google_oauth_redirect_uri or "").strip()
        params = {
            "client_id": cid,
            "redirect_uri": target_redirect,
            "response_type": "code",
            "scope": " ".join(GOOGLE_READONLY_SCOPES),
            "access_type": "offline",
            "prompt": "consent",
            "include_granted_scopes": "true",
            "state": state,
        }
        return f"{GOOGLE_OAUTH_AUTH_URL}?{urlencode(params)}"

    async def exchange_oauth_code(
        self,
        *,
        code: str,
        redirect_uri: str | None = None,
    ) -> dict[str, Any]:
        """Exchange an authorization code for encrypted-ready OAuth tokens."""
        cid = (settings.google_oauth_client_id or "").strip()
        csec = (settings.google_oauth_client_secret or "").strip()
        if not cid or not csec:
            raise GoogleNotConfiguredError(
                "GOOGLE_OAUTH_CLIENT_ID and GOOGLE_OAUTH_CLIENT_SECRET are required for OAuth."
            )
        target_redirect = (redirect_uri or settings.google_oauth_redirect_uri or "").strip()
        data = await self._post_token(
            GOOGLE_OAUTH_TOKEN_URL,
            {
                "code": code,
                "client_id": cid,
                "client_secret": csec,
                "redirect_uri": target_redirect,
                "grant_type": "authorization_code",
            },
        )
        expires_in = int(data.get("expires_in") or 3600)
        expires_at = datetime.now(UTC) + timedelta(seconds=expires_in)
        granted = validate_readonly_scopes(data.get("scope"))
        return {
            "auth_mode": "oauth",
            "access_token": str(data["access_token"]),
            "refresh_token": str(data.get("refresh_token") or ""),
            "expires_at": expires_at.isoformat(),
            "scopes": list(granted),
        }

    async def _mint_service_account_token(self, sa_info: dict[str, Any]) -> GoogleCredentials:
        assertion = _sign_service_account_jwt(sa_info, GOOGLE_READONLY_SCOPES)
        token_uri = str(sa_info.get("token_uri") or GOOGLE_OAUTH_TOKEN_URL)
        data = await self._post_token(
            token_uri,
            {
                "grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
                "assertion": assertion,
            },
        )
        expires_in = int(data.get("expires_in") or 3600)
        return GoogleCredentials(
            auth_mode="service_account",
            access_token=str(data["access_token"]),
            expires_at=datetime.now(UTC) + timedelta(seconds=expires_in),
            service_account_email=str(sa_info["client_email"]),
            scopes=GOOGLE_READONLY_SCOPES,
        )

    async def _refresh_oauth_token(
        self,
        db: AsyncSession,
        *,
        client_id: UUID,
        provider: str,
        payload: dict[str, Any],
    ) -> GoogleCredentials:
        refresh_token = str(payload.get("refresh_token") or "").strip()
        if not refresh_token:
            await self._mark_reconnect_required(
                db, client_id=client_id, provider=provider,
                reason=f"Missing OAuth refresh token. {TESTING_MODE_EXPIRE_NOTE}",
            )
            raise GoogleReconnectRequiredError(
                f"Google OAuth refresh token missing for {provider}. {TESTING_MODE_EXPIRE_NOTE}"
            )
        cid = (settings.google_oauth_client_id or "").strip()
        csec = (settings.google_oauth_client_secret or "").strip()
        if not cid or not csec:
            raise GoogleNotConfiguredError(
                "GOOGLE_OAUTH_CLIENT_ID and GOOGLE_OAUTH_CLIENT_SECRET are required to refresh OAuth tokens."
            )
        try:
            refreshed = await self._post_token(
                GOOGLE_OAUTH_TOKEN_URL,
                {
                    "client_id": cid,
                    "client_secret": csec,
                    "refresh_token": refresh_token,
                    "grant_type": "refresh_token",
                },
            )
        except GoogleReconnectRequiredError as exc:
            await self._mark_reconnect_required(
                db, client_id=client_id, provider=provider, reason=str(exc)
            )
            raise

        expires_in = int(refreshed.get("expires_in") or 3600)
        expires_at = datetime.now(UTC) + timedelta(seconds=expires_in)
        scopes_list = list(validate_readonly_scopes(refreshed.get("scope") or payload.get("scopes")))
        new_payload: dict[str, Any] = {
            "auth_mode": "oauth",
            "access_token": str(refreshed["access_token"]),
            "refresh_token": str(refreshed.get("refresh_token") or refresh_token),
            "expires_at": expires_at.isoformat(),
            "scopes": scopes_list,
        }
        enc = encrypt_credentials(new_payload)
        await db.execute(
            text("""
                UPDATE integrations
                SET tokens_enc = :enc,
                    token_expires_at = :exp,
                    auth_status = 'connected',
                    status = 'active',
                    sync_error = NULL
                WHERE client_id = CAST(:cid AS uuid) AND provider = :prov
            """),
            {"enc": enc, "exp": expires_at, "cid": str(client_id), "prov": provider},
        )
        return GoogleCredentials(
            auth_mode="oauth",
            access_token=str(refreshed["access_token"]),
            expires_at=expires_at,
            scopes=tuple(scopes_list),
        )

    @staticmethod
    async def _mark_reconnect_required(
        db: AsyncSession,
        *,
        client_id: UUID,
        provider: str,
        reason: str,
    ) -> None:
        await db.execute(
            text("""
                UPDATE integrations
                SET auth_status = 'reconnect_required',
                    status = 'error',
                    sync_status = 'error',
                    sync_error = :reason
                WHERE client_id = CAST(:cid AS uuid) AND provider = :prov
            """),
            {"cid": str(client_id), "prov": provider, "reason": reason[:500]},
        )

    @staticmethod
    async def mark_permission_denied(
        db: AsyncSession,
        *,
        client_id: UUID,
        provider: str,
        reason: str,
    ) -> None:
        await db.execute(
            text("""
                UPDATE integrations
                SET auth_status = 'permission_denied',
                    status = 'error',
                    sync_status = 'error',
                    sync_error = :reason
                WHERE client_id = CAST(:cid AS uuid) AND provider = :prov
            """),
            {"cid": str(client_id), "prov": provider, "reason": reason[:500]},
        )

    async def get_credentials(
        self,
        db: AsyncSession,
        *,
        client_id: UUID,
        provider: str,
    ) -> GoogleCredentials:
        """Resolve an active access token for ``provider`` ('gsc' or 'ga4').

        Priority:
          1. Per-integration encrypted Service Account secret (or env fallback when saved mode is service_account).
          2. Per-integration encrypted OAuth tokens (with automatic refresh).
          3. Server-wide env Service Account if configured cleanly.
        """
        row = (
            await db.execute(
                text("""
                    SELECT auth_mode, auth_status, tokens_enc, service_account_email, status, is_synthetic
                    FROM integrations
                    WHERE client_id = CAST(:cid AS uuid) AND provider = :prov
                    LIMIT 1
                """),
                {"cid": str(client_id), "prov": provider},
            )
        ).first()

        if row:
            auth_mode = str(row[0] or "oauth")
            tokens_enc = row[2]
            if row[5] or auth_mode == "demo":
                raise GoogleNotConfiguredError(
                    f"{provider.upper()} is in synthetic demo mode. Connect a real Google credential first."
                )

            decrypted: dict[str, Any] = {}
            if tokens_enc:
                decrypted = decrypt_credentials(tokens_enc)

            # Mode (a): Service Account stored per-integration or env fallback
            if auth_mode == "service_account" or decrypted.get("auth_mode") == "service_account":
                sa_info = decrypted if decrypted.get("private_key") else load_env_service_account()
                if sa_info is None:
                    raise GoogleNotConfiguredError(
                        "Service account selected but no service account JSON is stored or configured in env."
                    )
                return await self._mint_service_account_token(sa_info)

            # Mode (b): Read-only OAuth
            if auth_mode == "oauth" and decrypted:
                validate_readonly_scopes(decrypted.get("scopes"))
                exp_raw = str(decrypted.get("expires_at") or "")
                exp_dt: datetime | None = None
                if exp_raw:
                    try:
                        exp_dt = datetime.fromisoformat(exp_raw.replace("Z", "+00:00"))
                    except ValueError:
                        exp_dt = None
                now = datetime.now(UTC)
                acc = str(decrypted.get("access_token") or "").strip()
                if acc and exp_dt is not None and exp_dt > (now + timedelta(seconds=120)):
                    return GoogleCredentials(
                        auth_mode="oauth",
                        access_token=acc,
                        expires_at=exp_dt,
                        scopes=tuple(decrypted.get("scopes") or GOOGLE_READONLY_SCOPES),
                    )
                return await self._refresh_oauth_token(
                    db, client_id=client_id, provider=provider, payload=decrypted
                )

        # Fallback: env service account (first priority when no integration row overrides it)
        env_sa = load_env_service_account()
        if env_sa is not None:
            return await self._mint_service_account_token(env_sa)

        raise GoogleNotConfiguredError(
            f"No Google credentials connected for {provider.upper()}. Connect a Service Account or read-only OAuth."
        )


class GoogleAPIClient:
    """Quota-aware REST client for Google Search Console & Google Analytics Data/Admin APIs."""

    def __init__(
        self,
        http_client: httpx.AsyncClient | None = None,
        rate_limiter: AsyncRateLimiter | None = None,
        sleeper: Callable[[float], Awaitable[None]] = asyncio.sleep,
        max_retries: int = 3,
        base_backoff_s: float = 0.75,
    ) -> None:
        self._http = http_client
        self._limiter = rate_limiter or AsyncRateLimiter(settings.google_sync_max_qps)
        self._sleeper = sleeper
        self._max_retries = max_retries
        self._base_backoff_s = base_backoff_s
        self.api_calls_made = 0

    async def _request(
        self,
        method: str,
        url: str,
        *,
        access_token: str,
        params: dict[str, Any] | None = None,
        json_body: dict[str, Any] | None = None,
        property_label: str = "",
    ) -> dict[str, Any]:
        headers = {"Authorization": f"Bearer {access_token}"}
        last_err: Exception | None = None

        for attempt in range(self._max_retries + 1):
            await self._limiter.wait(self._sleeper)
            self.api_calls_made += 1

            if self._http is not None:
                resp = await self._http.request(
                    method, url, headers=headers, params=params, json=json_body
                )
            else:
                async with httpx.AsyncClient(timeout=30.0) as client:
                    resp = await client.request(
                        method, url, headers=headers, params=params, json=json_body
                    )

            if resp.status_code < 400:
                return dict(resp.json())

            # Never retry auth / permission / disabled-API / client errors
            err_body: dict[str, Any] = {}
            try:
                raw_json = resp.json()
                if isinstance(raw_json, dict) and isinstance(raw_json.get("error"), dict):
                    err_body = raw_json["error"]
            except Exception:
                err_body = {}
            err_msg = str(err_body.get("message") or resp.text or f"HTTP {resp.status_code}")

            if resp.status_code == 401:
                raise GoogleReconnectRequiredError(
                    f"Google access token rejected (401). {TESTING_MODE_EXPIRE_NOTE}"
                )
            if resp.status_code == 403:
                raw_details = err_body.get("details")
                details: list[Any] = raw_details if isinstance(raw_details, list) else []
                reasons = {
                    str(d.get("reason") or "").upper()
                    for d in details
                    if isinstance(d, dict)
                }
                activation_url: str | None = None
                service_name: str | None = None
                for d in details:
                    if not isinstance(d, dict):
                        continue
                    raw_meta = d.get("metadata")
                    meta: dict[str, Any] = raw_meta if isinstance(raw_meta, dict) else {}
                    if meta.get("activationUrl"):
                        activation_url = str(meta["activationUrl"])
                    if meta.get("service"):
                        service_name = str(meta["service"])
                    raw_links = d.get("links")
                    links: list[Any] = raw_links if isinstance(raw_links, list) else []
                    for lk in links:
                        if isinstance(lk, dict) and lk.get("url") and not activation_url:
                            activation_url = str(lk["url"])
                lower_msg = err_msg.lower()
                if (
                    "SERVICE_DISABLED" in reasons
                    or "ACCESS_NOT_CONFIGURED" in reasons
                    or "has not been used" in lower_msg
                    or "is disabled" in lower_msg
                    or "not enabled" in lower_msg
                ):
                    raise GoogleApiNotEnabledError(
                        err_msg[:300],
                        activation_url=activation_url,
                        service_name=service_name,
                    )
                raise GooglePermissionDeniedError(
                    f"Permission denied (403) accessing {property_label or url}: {err_msg[:260]}"
                )

            if resp.status_code == 404:
                raise GooglePropertyNotFoundError(
                    f"Property not found (404) for {property_label or url}: {err_msg[:240]}"
                )

            # Retryable quota / transient errors
            if resp.status_code in (429, 500, 502, 503, 504):
                retry_after = resp.headers.get("Retry-After")
                if retry_after and retry_after.isdigit():
                    delay = float(retry_after)
                else:
                    delay = self._base_backoff_s * (2**attempt) + random.uniform(0.0, 0.25)
                last_err = GoogleQuotaExceededError(
                    f"Google API returned {resp.status_code} after retry {attempt + 1}"
                )
                if attempt < self._max_retries:
                    await self._sleeper(delay)
                    continue
                raise last_err

            # Non-retryable 400/other 4xx
            if resp.status_code == 400:
                raise GoogleBadRequestError(f"Bad request (400) for {property_label or url}: {err_msg[:300]}")
            raise GoogleIntegrationError(f"Google API error ({resp.status_code}): {err_msg[:300]}")

        raise last_err or GoogleQuotaExceededError("Google API request exhausted retries.")

    async def list_gsc_properties(self, access_token: str) -> list[dict[str, str]]:
        """List accessible Search Console properties (sites)."""
        data = await self._request(
            "GET", GSC_SITES_URL, access_token=access_token, property_label="Search Console sites"
        )
        entries = data.get("siteEntry") or []
        return [
            {
                "site_url": str(e.get("siteUrl") or ""),
                "permission_level": str(e.get("permissionLevel") or "siteRestrictedUser"),
            }
            for e in entries
            if e.get("siteUrl")
        ]

    async def list_ga4_properties(self, access_token: str) -> list[dict[str, str]]:
        """List accessible GA4 properties across paginated account summaries."""
        results: list[dict[str, str]] = []
        page_token: str | None = None
        while True:
            params = {"pageToken": page_token} if page_token else None
            data = await self._request(
                "GET",
                GA4_ACCOUNT_SUMMARIES_URL,
                access_token=access_token,
                params=params,
                property_label="GA4 accountSummaries",
            )
            for acc in data.get("accountSummaries") or []:
                acc_name = str(acc.get("displayName") or acc.get("account") or "")
                for prop in acc.get("propertySummaries") or []:
                    pid = str(prop.get("property") or "")
                    if pid:
                        results.append(
                            {
                                "property_id": pid,
                                "display_name": str(prop.get("displayName") or pid),
                                "account_name": acc_name,
                            }
                        )
            page_token = data.get("nextPageToken")
            if not page_token:
                break
        return results

    async def fetch_gsc_daily(
        self,
        access_token: str,
        *,
        site_url: str,
        start_date: date,
        end_date: date,
    ) -> list[dict[str, Any]]:
        """Fetch daily aggregate clicks, impressions, CTR, position from GSC."""
        encoded = quote(site_url, safe="")
        url = f"{GSC_SITES_URL}/{encoded}/searchAnalytics/query"
        data = await self._request(
            "POST",
            url,
            access_token=access_token,
            json_body={
                "startDate": start_date.isoformat(),
                "endDate": end_date.isoformat(),
                "dimensions": ["date"],
                "rowLimit": 500,
            },
            property_label=f"GSC {site_url}",
        )
        out: list[dict[str, Any]] = []
        for row in data.get("rows") or []:
            keys = row.get("keys") or []
            if not keys:
                continue
            out.append(
                {
                    "day": date.fromisoformat(str(keys[0])),
                    "clicks": round(float(row.get("clicks") or 0)),
                    "impressions": round(float(row.get("impressions") or 0)),
                    "ctr": round(float(row.get("ctr") or 0.0), 6),
                    "position": round(float(row.get("position") or 0.0), 2),
                }
            )
        return out

    async def fetch_gsc_queries(
        self,
        access_token: str,
        *,
        site_url: str,
        start_date: date,
        end_date: date,
        row_cap_per_day: int = 250,
    ) -> list[dict[str, Any]]:
        """Fetch top (day, query, page) rows from GSC in quota-aware 14-day batches."""
        encoded = quote(site_url, safe="")
        url = f"{GSC_SITES_URL}/{encoded}/searchAnalytics/query"
        by_day: dict[date, list[dict[str, Any]]] = {}

        chunk_start = start_date
        while chunk_start <= end_date:
            chunk_end = min(end_date, chunk_start + timedelta(days=13))
            start_row = 0
            page_size = 5000
            while True:
                data = await self._request(
                    "POST",
                    url,
                    access_token=access_token,
                    json_body={
                        "startDate": chunk_start.isoformat(),
                        "endDate": chunk_end.isoformat(),
                        "dimensions": ["date", "query", "page"],
                        "rowLimit": page_size,
                        "startRow": start_row,
                    },
                    property_label=f"GSC {site_url}",
                )
                rows = data.get("rows") or []
                for row in rows:
                    keys = row.get("keys") or []
                    if len(keys) < 3:
                        continue
                    d = date.fromisoformat(str(keys[0]))
                    by_day.setdefault(d, []).append(
                        {
                            "day": d,
                            "query": str(keys[1]),
                            "page": str(keys[2]),
                            "clicks": round(float(row.get("clicks") or 0)),
                            "impressions": round(float(row.get("impressions") or 0)),
                            "position": round(float(row.get("position") or 0.0), 2),
                        }
                    )
                if len(rows) < page_size:
                    break
                start_row += page_size
            chunk_start = chunk_end + timedelta(days=1)

        # Enforce per-day row cap (top clicks, then impressions)
        capped: list[dict[str, Any]] = []
        cap = max(1, int(row_cap_per_day))
        for _d, items in sorted(by_day.items()):
            items.sort(key=lambda r: (-int(r["clicks"]), -int(r["impressions"]), r["query"]))
            capped.extend(items[:cap])
        return capped

    async def fetch_ga4_report(
        self,
        access_token: str,
        *,
        property_id: str,
        start_date: date,
        end_date: date,
    ) -> list[dict[str, Any]]:
        """Fetch daily GA4 sessionSource / sessionMedium rows via v1beta runReport."""
        norm_prop = property_id if property_id.startswith("properties/") else f"properties/{property_id}"
        url = f"{GA4_DATA_BASE_URL}/{norm_prop}:runReport"
        results: list[dict[str, Any]] = []
        offset = 0
        limit = 10000

        while True:
            data = await self._request(
                "POST",
                url,
                access_token=access_token,
                json_body={
                    "dateRanges": [
                        {"startDate": start_date.isoformat(), "endDate": end_date.isoformat()}
                    ],
                    "dimensions": [
                        {"name": "date"},
                        {"name": "sessionSource"},
                        {"name": "sessionMedium"},
                    ],
                    "metrics": [
                        {"name": "sessions"},
                        {"name": "engagedSessions"},
                        {"name": "keyEvents"},
                    ],
                    "limit": limit,
                    "offset": offset,
                },
                property_label=f"GA4 {norm_prop}",
            )
            rows = data.get("rows") or []
            for r in rows:
                dims = r.get("dimensionValues") or []
                mets = r.get("metricValues") or []
                if len(dims) < 3 or len(mets) < 3:
                    continue
                raw_day = str(dims[0].get("value") or "")
                parsed_day = (
                    datetime.strptime(raw_day, "%Y%m%d").date()
                    if len(raw_day) == 8 and raw_day.isdigit()
                    else date.fromisoformat(raw_day)
                )
                results.append(
                    {
                        "day": parsed_day,
                        "source": str(dims[1].get("value") or "(not set)"),
                        "medium": str(dims[2].get("value") or "(none)"),
                        "sessions": round(float(mets[0].get("value") or 0)),
                        "engaged_sessions": round(float(mets[1].get("value") or 0)),
                        "conversions": round(float(mets[2].get("value") or 0)),
                    }
                )
            row_count = int(data.get("rowCount") or len(rows))
            offset += len(rows)
            if not rows or offset >= row_count:
                break
        return results
