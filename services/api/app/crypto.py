"""Cryptographic helpers for encrypting and decrypting sensitive credentials.

Uses AES-256-GCM authenticated encryption with a 12-byte random nonce
prepended to the ciphertext.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
from typing import Any, cast

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from services.api.app.config import settings
from services.api.app.logging import get_logger
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

logger = get_logger(__name__)

# Fallback development key seed if ENCRYPTION_KEY is not configured
DEV_FALLBACK_SEED = b"footnote-dev-default-encryption-seed-2026"
_VERSIONED_PREFIX = b"v2:"

SENSITIVE_KEY_SUBSTRINGS = (
    "password",
    "app_password",
    "secret",
    "token",
    "api_key",
    "key",
    "private",
    "auth",
)


def _derive_aes_key(raw_material: str) -> bytes:
    """Derive a 32-byte AES-256 key from base64, hex, or passphrase material."""
    raw = raw_material.strip()
    try:
        decoded = base64.b64decode(raw)
        if len(decoded) == 32:
            return decoded
    except Exception:
        pass

    try:
        decoded_hex = bytes.fromhex(raw)
        if len(decoded_hex) == 32:
            return decoded_hex
    except Exception:
        pass

    return hashlib.sha256(raw.encode("utf-8")).digest()


def get_encryption_key() -> bytes:
    """Derive the active 32-byte AES key from settings.encryption_key."""
    raw = (settings.encryption_key or "").strip()
    is_prod = (settings.environment or "").strip().lower() == "production"
    if not raw:
        if is_prod:
            raise RuntimeError("ENCRYPTION_KEY must not be empty in production.")
        return hashlib.sha256(DEV_FALLBACK_SEED).digest()
    if is_prod and (raw.upper().startswith("CHANGE_ME") or "change-me" in raw.lower()):
        raise RuntimeError("ENCRYPTION_KEY must not use a CHANGE_ME placeholder in production.")
    return _derive_aes_key(raw)


def get_active_key_id() -> str:
    """Normalized key identifier stored with versioned ciphertexts."""
    kid = (settings.encryption_key_id or "v1").strip().replace(":", "_")
    return kid or "v1"


def get_decryption_keyring() -> list[tuple[str, bytes]]:
    """Return ordered (key_id, 32-byte key) pairs: current key followed by previous keys.

    ``ENCRYPTION_PREVIOUS_KEYS`` accepts either comma-separated ``kid:secret`` entries
    or comma-separated raw key strings.
    """
    active_kid = get_active_key_id()
    ring: list[tuple[str, bytes]] = [(active_kid, get_encryption_key())]
    seen_keys = {ring[0][1]}

    prev_raw = (settings.encryption_previous_keys or "").strip()
    if not prev_raw:
        return ring

    for idx, entry in enumerate(prev_raw.split(","), start=1):
        item = entry.strip()
        if not item:
            continue
        if ":" in item:
            kid_part, secret_part = item.split(":", 1)
            kid = kid_part.strip() or f"prev_{idx}"
            secret = secret_part.strip()
        else:
            kid = f"prev_{idx}"
            secret = item
        if not secret:
            continue
        derived = _derive_aes_key(secret)
        if derived not in seen_keys:
            ring.append((kid, derived))
            seen_keys.add(derived)
    return ring


def encrypt_credentials(config: dict[str, Any]) -> bytes:
    """Encrypt a dictionary of credentials into versioned AES-256-GCM byte payload.

    Format: ``b"v2:" + key_id + b":" + [12-byte nonce][ciphertext + 16-byte tag]``.
    """
    if not config:
        return b""

    key = get_encryption_key()
    kid = get_active_key_id().encode("utf-8")
    aesgcm = AESGCM(key)
    nonce = os.urandom(12)
    payload_bytes = json.dumps(config, separators=(",", ":")).encode("utf-8")
    ciphertext = aesgcm.encrypt(nonce, payload_bytes, None)
    return _VERSIONED_PREFIX + kid + b":" + nonce + ciphertext


def _parse_ciphertext(raw_bytes: bytes) -> tuple[str | None, bytes, bytes]:
    if raw_bytes.startswith(_VERSIONED_PREFIX):
        rest = raw_bytes[len(_VERSIONED_PREFIX) :]
        sep = rest.find(b":")
        if sep > 0 and len(rest) >= sep + 1 + 28:
            kid = rest[:sep].decode("utf-8", errors="replace")
            body = rest[sep + 1 :]
            return kid, body[:12], body[12:]
    if len(raw_bytes) < 28:
        raise ValueError("Encrypted configuration payload is too short or corrupted.")
    return None, raw_bytes[:12], raw_bytes[12:]


def decrypt_credentials(config_enc: bytes | memoryview | None) -> dict[str, Any]:
    """Decrypt legacy or versioned AES-256-GCM payloads using active or previous keys."""
    if not config_enc:
        return {}

    raw_bytes = bytes(config_enc)
    kid_hint, nonce, ciphertext = _parse_ciphertext(raw_bytes)
    keyring = get_decryption_keyring()

    ordered_keys: list[tuple[str, bytes]] = []
    if kid_hint:
        ordered_keys.extend(pair for pair in keyring if pair[0] == kid_hint)
        ordered_keys.extend(pair for pair in keyring if pair[0] != kid_hint)
    else:
        ordered_keys = keyring

    last_exc: Exception | None = None
    for _, key in ordered_keys:
        try:
            decrypted_bytes = AESGCM(key).decrypt(nonce, ciphertext, None)
            return cast(dict[str, Any], json.loads(decrypted_bytes.decode("utf-8")))
        except Exception as exc:
            last_exc = exc
            continue

    logger.error("credentials_decryption_failed", key_id_hint=kid_hint, error=str(last_exc))
    raise ValueError("Failed to decrypt credentials payload (invalid key or ciphertext)") from last_exc


def needs_reencryption(config_enc: bytes | memoryview | None) -> bool:
    """Return True if ciphertext is legacy unversioned or encrypted under a non-active key_id."""
    if not config_enc:
        return False
    raw_bytes = bytes(config_enc)
    if not raw_bytes.startswith(_VERSIONED_PREFIX):
        return True
    kid_hint, _, _ = _parse_ciphertext(raw_bytes)
    return kid_hint != get_active_key_id()


async def reencrypt_all_secrets(
    db: AsyncSession,
    *,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Re-encrypt stored credential blobs under the active ENCRYPTION_KEY / ENCRYPTION_KEY_ID."""
    active_kid = get_active_key_id()
    tables_checked = {"publish_targets": 0, "integrations": 0}
    reencrypted = {"publish_targets": 0, "integrations": 0}
    skipped_unparseable = 0

    pt_rows = (
        await db.execute(text("SELECT id, config_enc FROM publish_targets WHERE config_enc IS NOT NULL AND length(config_enc) > 0"))
    ).all()
    for r in pt_rows:
        tables_checked["publish_targets"] += 1
        if not needs_reencryption(r.config_enc):
            continue
        try:
            plaintext = decrypt_credentials(r.config_enc)
        except ValueError:
            skipped_unparseable += 1
            continue
        reencrypted["publish_targets"] += 1
        if not dry_run:
            await db.execute(
                text("UPDATE publish_targets SET config_enc = :enc, updated_at = now() WHERE id = :id"),
                {"id": str(r.id), "enc": encrypt_credentials(plaintext)},
            )

    int_rows = (
        await db.execute(
            text(
                "SELECT id, tokens_enc FROM integrations WHERE tokens_enc IS NOT NULL AND length(tokens_enc) > 0 AND tokens_enc != 'demo_token'::bytea"
            )
        )
    ).all()
    for r in int_rows:
        tables_checked["integrations"] += 1
        if not needs_reencryption(r.tokens_enc):
            continue
        try:
            plaintext = decrypt_credentials(r.tokens_enc)
        except ValueError:
            skipped_unparseable += 1
            continue
        reencrypted["integrations"] += 1
        if not dry_run:
            await db.execute(
                text("UPDATE integrations SET tokens_enc = :enc, updated_at = now() WHERE id = :id"),
                {"id": str(r.id), "enc": encrypt_credentials(plaintext)},
            )

    if not dry_run:
        await db.commit()

    return {
        "dry_run": dry_run,
        "active_key_id": active_kid,
        "scanned": tables_checked,
        "reencrypted": reencrypted,
        "total_reencrypted": reencrypted["publish_targets"] + reencrypted["integrations"],
        "skipped_unparseable": skipped_unparseable,
    }


def mask_credentials(config: dict[str, Any] | None) -> dict[str, Any]:
    """Return a copy of the config dictionary with sensitive fields masked.

    Replaces passwords, API keys, tokens, and secrets with masked placeholders
    so they can be safely displayed in the Ops console or API responses.
    """
    if not config:
        return {}

    masked: dict[str, Any] = {}
    for key, value in config.items():
        k_lower = key.lower()
        is_sensitive = any(sub in k_lower for sub in SENSITIVE_KEY_SUBSTRINGS)

        if is_sensitive and isinstance(value, str) and value:
            if len(value) > 8:
                masked[key] = f"{value[:2]}••••••••{value[-2:]}"
            else:
                masked[key] = "••••••••"
        elif isinstance(value, dict):
            masked[key] = mask_credentials(value)
        else:
            masked[key] = value

    return masked
