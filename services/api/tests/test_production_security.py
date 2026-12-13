"""Tests enforcing fail-closed secret checks when ENVIRONMENT=production."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from services.api.app.config import settings
from services.api.app.crypto import encrypt_credentials
from services.api.app.main import app


def _set_valid_prod(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "environment", "production")
    monkeypatch.setattr(settings, "encryption_key", "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=")
    monkeypatch.setattr(settings, "supabase_jwt_secret", "prod-jwt-secret-with-high-entropy-value-987654")
    monkeypatch.setattr(settings, "database_url", "postgresql+asyncpg://appuser:S3cur3ProdDbPass!@db.internal:5432/footnote")
    monkeypatch.setattr(settings, "database_url_sync", "postgresql://appuser:S3cur3ProdDbPass!@db.internal:5432/footnote")


def test_production_startup_refuses_empty_or_default_secrets(monkeypatch: pytest.MonkeyPatch) -> None:
    """FastAPI lifespan must refuse to boot in production when any core secret is empty or default."""
    _set_valid_prod(monkeypatch)
    monkeypatch.setattr(settings, "encryption_key", "")
    with pytest.raises(RuntimeError, match="ENCRYPTION_KEY"), TestClient(app):
        pass

    _set_valid_prod(monkeypatch)
    monkeypatch.setattr(settings, "encryption_key", "CHANGE_ME_BASE64_32_BYTE_KEY")
    with pytest.raises(RuntimeError, match="ENCRYPTION_KEY"), TestClient(app):
        pass

    _set_valid_prod(monkeypatch)
    monkeypatch.setattr(settings, "supabase_jwt_secret", "super-secret-jwt-key-for-local-dev-change-me")
    with pytest.raises(RuntimeError, match="SUPABASE_JWT_SECRET"), TestClient(app):
        pass

    _set_valid_prod(monkeypatch)
    monkeypatch.setattr(settings, "database_url", "postgresql+asyncpg://postgres:postgres@db.internal:5432/footnote")
    monkeypatch.setattr(settings, "database_url_sync", "postgresql://postgres:postgres@db.internal:5432/footnote")
    with pytest.raises(RuntimeError, match="DATABASE_URL"), TestClient(app):
        pass

    _set_valid_prod(monkeypatch)
    monkeypatch.setattr(settings, "database_url", "postgresql+asyncpg://postgres:CHANGE_ME_LOCAL_DEV_POSTGRES@localhost:5432/footnote")
    monkeypatch.setattr(settings, "database_url_sync", "postgresql://postgres:CHANGE_ME_LOCAL_DEV_POSTGRES@localhost:5432/footnote")
    with pytest.raises(RuntimeError, match="DATABASE_URL"), TestClient(app):
        pass


def test_production_crypto_refuses_fallback_seed(monkeypatch: pytest.MonkeyPatch) -> None:
    _set_valid_prod(monkeypatch)
    monkeypatch.setattr(settings, "encryption_key", "")
    with pytest.raises(RuntimeError, match="ENCRYPTION_KEY"):
        encrypt_credentials({"api_key": "secret"})


def test_production_startup_succeeds_with_strong_secrets(monkeypatch: pytest.MonkeyPatch) -> None:
    _set_valid_prod(monkeypatch)
    # Note: assert_production_safe validates cleanly without needing an external DB at db.internal
    settings.assert_production_safe()
