"""Structured logging setup using structlog with automatic secret redaction."""

from __future__ import annotations

import logging
import re
import sys
from collections.abc import MutableMapping
from typing import Any

import structlog

_SENSITIVE_KEY_TOKENS = (
    "password",
    "passwd",
    "secret",
    "token",
    "api_key",
    "apikey",
    "private_key",
    "authorization",
    "cookie",
    "csrf",
    "encryption_key",
    "jwt",
    "dsn",
    "credentials",
    "client_secret",
    "app_password",
)

_SAFE_ALLOW_KEYS = frozenset({
    "tokens_in",
    "tokens_out",
    "tokens_used",
    "key_preview",
    "encryption_key_id",
    "key_id_hint",
    "active_key_id",
    "action_key",
    "rate_key",
})

_INLINE_SECRET_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"(?i)\bBearer\s+[A-Za-z0-9\-._~+/]+=*"), "Bearer [REDACTED]"),
    (re.compile(r"(?i)(postgresql(?:\+asyncpg)?://[^:\s/]+:)([^@\s]+)(@)"), r"\1[REDACTED]\3"),
    (re.compile(r"\bsk-(?:proj-|ant-|live-|test-)?[A-Za-z0-9_-]{16,}\b"), "[REDACTED_API_KEY]"),
    (re.compile(r"\bAIza[0-9A-Za-z\-_]{20,}\b"), "[REDACTED_GOOGLE_KEY]"),
    (re.compile(r"\b(?:xai|pplx)-[A-Za-z0-9_-]{16,}\b"), "[REDACTED_API_KEY]"),
    (re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b"), "[REDACTED_GH_TOKEN]"),
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z ]*PRIVATE KEY-----"), "[REDACTED_PRIVATE_KEY]"),
)


def redact_text(value: str) -> str:
    """Scrub inline credential/secret patterns from arbitrary log strings."""
    cleaned = value
    for pattern, repl in _INLINE_SECRET_PATTERNS:
        cleaned = pattern.sub(repl, cleaned)
    return cleaned


def redact_value(val: Any, *, key_name: str = "") -> Any:
    """Recursively scrub sensitive dict keys and inline secret tokens."""
    k_lower = key_name.lower()
    if k_lower and k_lower not in _SAFE_ALLOW_KEYS and any(tok in k_lower for tok in _SENSITIVE_KEY_TOKENS):
        return "[REDACTED]"
    if isinstance(val, str):
        return redact_text(val)
    if isinstance(val, dict):
        return {k: redact_value(v, key_name=str(k)) for k, v in val.items()}
    if isinstance(val, list):
        return [redact_value(item, key_name=key_name) for item in val]
    if isinstance(val, tuple):
        return tuple(redact_value(item, key_name=key_name) for item in val)
    return val


def redact_sensitive_processor(
    _logger: Any,
    _method_name: str,
    event_dict: MutableMapping[str, Any],
) -> MutableMapping[str, Any]:
    """Structlog processor stripping sensitive fields and inline secrets before rendering."""
    for key in list(event_dict.keys()):
        if key in ("event", "logger", "level", "timestamp"):
            if isinstance(event_dict[key], str):
                event_dict[key] = redact_text(event_dict[key])
            continue
        event_dict[key] = redact_value(event_dict[key], key_name=str(key))
    return event_dict


def setup_logging(log_level: str = "debug", *, environment: str | None = None) -> None:
    """Configure structlog with redaction and JSON (production) or Console (dev) rendering."""
    env_val = (environment or "").strip().lower()
    shared_processors: list[structlog.types.Processor] = [
        structlog.contextvars.merge_contextvars,
        structlog.stdlib.add_logger_name,
        structlog.stdlib.add_log_level,
        structlog.stdlib.PositionalArgumentsFormatter(),
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.processors.StackInfoRenderer(),
        structlog.processors.UnicodeDecoder(),
        redact_sensitive_processor,
    ]

    structlog.configure(
        processors=[
            *shared_processors,
            structlog.stdlib.ProcessorFormatter.wrap_for_formatter,
        ],
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=structlog.stdlib.BoundLogger,
        cache_logger_on_first_use=True,
    )

    renderer: structlog.types.Processor = (
        structlog.processors.JSONRenderer() if env_val == "production" else structlog.dev.ConsoleRenderer()
    )
    formatter = structlog.stdlib.ProcessorFormatter(
        processors=[
            structlog.stdlib.ProcessorFormatter.remove_processors_meta,
            renderer,
        ],
    )

    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(formatter)

    root = logging.getLogger()
    root.handlers.clear()
    root.addHandler(handler)
    root.setLevel(getattr(logging, log_level.upper(), logging.DEBUG))


def get_logger(name: str) -> structlog.stdlib.BoundLogger:
    """Return a bound logger with the given name."""
    logger: structlog.stdlib.BoundLogger = structlog.get_logger(name)
    return logger
