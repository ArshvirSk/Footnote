"""Sentry initialization (PII-scrubbed) and request context utilities."""

from __future__ import annotations

import re
from typing import Any

from services.api.app.config import settings
from services.api.app.logging import get_logger, redact_text, redact_value

logger = get_logger(__name__)

_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_CLIENT_PATH_RE = re.compile(
    r"^/(?:api/v1/(?:clients|reports)/|feeds/|api/v1/admin/clients/)([0-9a-fA-F-]{36})(?:/|$)"
)
_SCRUB_HEADERS = frozenset({"authorization", "cookie", "set-cookie", "x-csrf-token", "x-internal-service", "x-api-key"})


def _scrub_emails(val: Any) -> Any:
    if isinstance(val, str):
        return _EMAIL_RE.sub("[REDACTED_EMAIL]", val)
    if isinstance(val, dict):
        return {k: _scrub_emails(v) for k, v in val.items()}
    if isinstance(val, list):
        return [_scrub_emails(v) for v in val]
    return val


def scrub_sentry_event(event: dict[str, Any], _hint: Any = None) -> dict[str, Any]:
    """Remove PII, auth headers, cookies, emails, and secret tokens before sending to Sentry."""
    cleaned: dict[str, Any] = redact_value(dict(event))

    if isinstance(cleaned.get("user"), dict):
        user_obj = dict(cleaned["user"])
        for k in ("email", "ip_address", "username", "name"):
            if k in user_obj:
                user_obj[k] = "[REDACTED]"
        cleaned["user"] = user_obj

    if isinstance(cleaned.get("request"), dict):
        req_obj = dict(cleaned["request"])
        if isinstance(req_obj.get("headers"), dict):
            req_obj["headers"] = {
                k: ("[REDACTED]" if str(k).lower() in _SCRUB_HEADERS else redact_text(str(v)))
                for k, v in req_obj["headers"].items()
            }
        if "cookies" in req_obj:
            req_obj["cookies"] = "[REDACTED]"
        if isinstance(req_obj.get("data"), (dict, list, str)):
            req_obj["data"] = redact_value(_scrub_emails(req_obj["data"]))
        if isinstance(req_obj.get("query_string"), str):
            req_obj["query_string"] = redact_text(_EMAIL_RE.sub("[REDACTED_EMAIL]", req_obj["query_string"]))
        cleaned["request"] = req_obj

    if isinstance(cleaned.get("extra"), dict):
        cleaned["extra"] = redact_value(_scrub_emails(cleaned["extra"]))
    if isinstance(cleaned.get("contexts"), dict):
        cleaned["contexts"] = redact_value(_scrub_emails(cleaned["contexts"]))
    if isinstance(cleaned.get("message"), str):
        cleaned["message"] = _EMAIL_RE.sub("[REDACTED_EMAIL]", redact_text(cleaned["message"]))

    return cleaned


def init_sentry(*, with_fastapi: bool = True) -> bool:
    """Initialize Sentry SDK with PII scrubbing when SENTRY_DSN is set."""
    dsn = (settings.sentry_dsn or "").strip()
    if not dsn:
        return False
    try:
        import sentry_sdk
        from sentry_sdk.integrations.fastapi import FastApiIntegration
        from sentry_sdk.integrations.starlette import StarletteIntegration

        integrations = [StarletteIntegration(), FastApiIntegration()] if with_fastapi else []
        sentry_sdk.init(
            dsn=dsn,
            environment=settings.environment,
            traces_sample_rate=float(settings.sentry_traces_sample_rate),
            send_default_pii=False,
            before_send=scrub_sentry_event,  # type: ignore[arg-type]
            integrations=integrations,
        )
        logger.info("sentry_initialized", environment=settings.environment)
        return True
    except Exception as exc:
        logger.warning("sentry_init_failed", error=str(exc))
        return False


def extract_client_id_from_request_path(path: str, query_client_id: str | None = None) -> str | None:
    """Extract UUID client_id from standard API/Feeds routes or query parameter for log correlation."""
    match = _CLIENT_PATH_RE.match(path)
    if match:
        return match.group(1)
    if query_client_id and re.fullmatch(r"[0-9a-fA-F-]{36}", query_client_id.strip()):
        return query_client_id.strip()
    return None
