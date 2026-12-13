"""Tests for the API health and readiness probe endpoints."""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient
from services.api.app.main import app

client = TestClient(app)


class TestHealth:
    """Health & readiness endpoint tests."""

    def test_health_returns_ok(self) -> None:
        response = client.get("/health")
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "ok"
        assert "environment" in data
        assert "version" in data

    def test_health_returns_version(self) -> None:
        response = client.get("/health")
        data = response.json()
        assert data["version"] == "0.1.0"

    def test_ready_returns_200_when_dependencies_ok(self) -> None:
        with (
            patch("services.api.app.routes.health._check_database", new=AsyncMock(return_value=True)),
            patch("services.api.app.routes.health._check_redis", new=AsyncMock(return_value=True)),
        ):
            response = client.get("/ready")
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "ready"
        assert data["database"] == "ok"
        assert data["redis"] == "ok"

    def test_ready_returns_503_without_leaking_secrets_when_degraded(self) -> None:
        with (
            patch("services.api.app.routes.health._check_database", new=AsyncMock(return_value=False)),
            patch("services.api.app.routes.health._check_redis", new=AsyncMock(return_value=True)),
        ):
            response = client.get("/ready")
        assert response.status_code == 503
        data = response.json()
        assert data["status"] == "not_ready"
        assert data["database"] == "unavailable"
        assert data["redis"] == "ok"
        assert "postgres://" not in response.text
        assert "password" not in response.text.lower()
