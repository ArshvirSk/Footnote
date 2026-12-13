"""Milestone 11 & Reboot verification tests: Phase 1 security/contract fixes,
Phase 2 honest telemetry & CSV ops, and Phase 3 competitive moat features.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

import psycopg2
import pytest
from fastapi.testclient import TestClient
from jose import jwt
from services.api.app.config import settings
from services.api.app.db import async_session_factory, engine
from services.api.app.main import app
from services.api.tests.conftest import CLIENT_A_ID, ORG_A_ID, get_admin_dsn
from services.workers.app.adapters import GeminiSearchAdapter, InMemoryTokenBucket
from services.workers.app.cms_adapters import GhostPublishClient
from services.workers.app.daemon import DaemonScheduler
from services.workers.app.parser import check_brand_accuracy

TODAY = datetime.now(UTC).date()


@pytest.fixture(scope="module")
def client() -> Iterator[TestClient]:
    with TestClient(app) as c:
        yield c
        assert c.portal is not None
        c.portal.call(engine.dispose)


@pytest.fixture(scope="module")
def temp_client_id() -> Iterator[str]:
    cid = str(uuid4())
    conn = psycopg2.connect(get_admin_dsn())
    conn.autocommit = True
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO clients (id, org_id, name, primary_domain, industry)
                VALUES (%s, %s, %s, %s, %s)
                """,
                (cid, str(ORG_A_ID), "M11 Acme Co", "m11-acme.invalid", "B2B SaaS"),
            )
        yield cid
    finally:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM clients WHERE id = %s", (cid,))
        conn.close()


def _token(client: TestClient, email: str = "user_a@test.com") -> str:
    res = client.post("/api/v1/auth/dev-login", json={"email": email})
    assert res.status_code == 200, res.text
    return str(res.json()["access_token"])


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_storage_unsigned_download_requires_auth(client: TestClient) -> None:
    """Unsigned artifact downloads must reject unauthenticated callers (401)."""
    res = client.get("/api/v1/storage/artifacts/nonexistent-test.html")
    assert res.status_code == 401


def test_api_security_headers_present(client: TestClient) -> None:
    """API responses set baseline security headers and disable caching on auth routes."""
    health_res = client.get("/health")
    assert health_res.status_code == 200
    assert health_res.headers.get("x-content-type-options") == "nosniff"
    assert health_res.headers.get("x-frame-options") == "DENY"
    assert health_res.headers.get("referrer-policy") == "strict-origin-when-cross-origin"

    tok = _token(client, "user_a@test.com")
    me_res = client.get(
        "/api/v1/auth/me",
        headers={**_auth(tok), "Origin": "http://localhost:3000"},
    )
    assert me_res.status_code == 200
    assert me_res.headers.get("cache-control") == "no-store"
    assert me_res.headers.get("access-control-allow-origin") == "http://localhost:3000"


def test_reports_cross_tenant_isolation(client: TestClient) -> None:
    """Org B operator cannot list or generate reports for Org A's client."""
    tok_b = _token(client, "user_b@test.com")
    list_res = client.get(f"/api/v1/reports/{CLIENT_A_ID}", headers=_auth(tok_b))
    assert list_res.status_code == 403
    gen_res = client.post(
        f"/api/v1/reports/{CLIENT_A_ID}/generate",
        headers=_auth(tok_b),
        json={"period_days": 7},
    )
    assert gen_res.status_code == 403


def test_ghost_jwt_signs_valid_hs256_token() -> None:
    """GhostPublishClient._generate_jwt_token must produce a verifiable HS256 JWT."""
    key_id = "kid_test_123"
    secret_hex = "00112233445566778899aabbccddeeff"
    ghost = GhostPublishClient(
        admin_api_url="https://ghost.example.com",
        admin_api_key=f"{key_id}:{secret_hex}",
    )
    token = ghost._generate_jwt_token()
    decoded = jwt.decode(
        token,
        bytes.fromhex(secret_hex),
        algorithms=["HS256"],
        audience="/admin/",
    )
    assert decoded["aud"] == "/admin/"
    header = jwt.get_unverified_header(token)
    assert header["kid"] == key_id
    assert header["alg"] == "HS256"


def test_prompts_csv_import_and_export_roundtrip(client: TestClient, temp_client_id: str) -> None:
    """Bulk CSV import inserts deduplicated prompts and CSV export round-trips them."""
    tok = _token(client, "user_a@test.com")
    csv_payload = (
        "prompt,kind,funnel_stage,lead_intent_score\n"
        "\"Best SOC 2 automation tools for startups\",ai_prompt,bofu,9\n"
        "\"Best SOC 2 automation tools for startups\",ai_prompt,bofu,9\n"
        "\"How does M11 Acme Co compare to Vanta\",ai_prompt,bofu,8\n"
    )
    imp = client.post(
        f"/api/v1/clients/{temp_client_id}/prompts/import-csv",
        headers=_auth(tok),
        json={"csv_text": csv_payload},
    )
    assert imp.status_code == 200, imp.text
    imp_data = imp.json()
    assert imp_data["created"] == 2
    assert imp_data["skipped_duplicates"] >= 1

    exp = client.get(
        f"/api/v1/clients/{temp_client_id}/prompts/export-csv",
        headers=_auth(tok),
    )
    assert exp.status_code == 200, exp.text
    assert "text/csv" in exp.headers.get("content-type", "")
    assert "prompt,kind,funnel_stage,lead_intent_score,is_active,source" in exp.text
    assert "Best SOC 2 automation tools for startups" in exp.text
    assert "How does M11 Acme Co compare to Vanta" in exp.text


def test_gemini_adapter_extracts_search_queries() -> None:
    """Gemini groundingMetadata.webSearchQueries is surfaced in RawAnswer.search_queries."""
    adapter = GeminiSearchAdapter(api_key="dummy-key", bucket=InMemoryTokenBucket("gemini", 10, 10.0))
    raw = adapter._parse_response(
        {
            "candidates": [
                {
                    "content": {"parts": [{"text": "M11 Acme Co is an observability tool [1]."}]},
                    "groundingMetadata": {
                        "webSearchQueries": ["m11 acme co pricing", "best observability tools"],
                        "groundingChunks": [
                            {"web": {"uri": "https://m11-acme.invalid/pricing", "title": "Pricing"}}
                        ],
                    },
                }
            ]
        }
    )
    assert raw.search_queries == ["m11 acme co pricing", "best observability tools"]
    assert len(raw.citations) == 1


def test_brand_accuracy_hallucination_detector() -> None:
    """Hallucination checker catches banned claims, negative drift, and clean answers."""
    status_banned, flags_banned = check_brand_accuracy(
        "M11 Acme Co offers unlimited free HIPAA audits for life.",
        "M11 Acme Co",
        banned_claims=["free HIPAA audits"],
        positioning="Enterprise security compliance",
    )
    assert status_banned == "hallucination"
    assert any(f.get("kind") == "banned_claim" for f in flags_banned)

    status_neg, flags_neg = check_brand_accuracy(
        "M11 Acme Co was discontinued in 2024 and shut down all services.",
        "M11 Acme Co",
        positioning="Active compliance automation",
    )
    assert status_neg == "hallucination"
    assert any(f.get("kind") == "negative_drift" for f in flags_neg)

    status_ok, flags_ok = check_brand_accuracy(
        "M11 Acme Co is widely used by SaaS startups for automated security compliance.",
        "M11 Acme Co",
        banned_claims=["free HIPAA audits"],
        positioning="Enterprise security compliance",
    )
    assert status_ok == "accurate"
    assert flags_ok == []


def test_onboarding_auto_calibrate_and_edge_telemetry(
    client: TestClient,
    temp_client_id: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """1-click onboarding calibrates a client, and edge telemetry + llms.txt round-trip."""
    tok = _token(client, "user_a@test.com")

    async def _fake_fetch(_domain: str) -> dict[str, Any]:
        return {
            "reachable": False,
            "title": "M11 Acme Co — Security Compliance",
            "description": "Automated compliance and audit readiness for SaaS teams.",
        }

    monkeypatch.setattr("services.api.app.onboarding._fetch_homepage_meta", _fake_fetch)

    cal = client.post(
        f"/api/v1/clients/{temp_client_id}/onboarding/auto-calibrate",
        headers=_auth(tok),
        json={"target_prompts": 25, "run_audit": False, "run_mock_baseline": False},
    )
    assert cal.status_code == 200, cal.text
    cal_data = cal.json()
    assert cal_data["profile_seeded"] is True
    assert cal_data["personas_created"] >= 2
    assert cal_data["prompts_created"] >= 20
    assert len(cal_data["configured_engines"]) >= 1
    assert len(cal_data["steps"]) >= 5
    assert len(cal_data["created_prompts_sample"]) >= 1

    # Simulated baseline run is blocked on non-demo websites and succeeds explicitly on is_demo=true
    sim_blocked = client.post(
        f"/api/v1/clients/{temp_client_id}/collection/run",
        headers=_auth(tok),
        json={"mock": True},
    )
    assert sim_blocked.status_code == 400, sim_blocked.text

    demo_conn = psycopg2.connect(get_admin_dsn())
    demo_conn.autocommit = True
    try:
        with demo_conn.cursor() as cur:
            cur.execute("UPDATE clients SET is_demo = TRUE WHERE id = %s", (temp_client_id,))
        sim = client.post(
            f"/api/v1/clients/{temp_client_id}/collection/run",
            headers=_auth(tok),
            json={"mock": True},
        )
        assert sim.status_code == 202, sim.text
    finally:
        with demo_conn.cursor() as cur:
            cur.execute("UPDATE clients SET is_demo = FALSE WHERE id = %s", (temp_client_id,))
        demo_conn.close()
    health = client.get(f"/api/v1/clients/{temp_client_id}/collection/health?days=7", headers=_auth(tok))
    assert health.status_code == 200, health.text
    assert "configured_engines" in health.json()

    # Edge bot-hit rejects when token unset or wrong, succeeds when configured
    monkeypatch.setattr(settings, "edge_service_token", "test-edge-secret")
    bad_hit = client.post(
        f"/api/v1/clients/{temp_client_id}/edge/bot-hit",
        headers={"X-Internal-Service": "wrong"},
        json={"bot_name": "GPTBot", "path": "/llms.txt"},
    )
    assert bad_hit.status_code == 401

    ok_hit = client.post(
        f"/api/v1/clients/{temp_client_id}/edge/bot-hit",
        headers={"X-Internal-Service": "test-edge-secret"},
        json={
            "bot_name": "GPTBot",
            "path": "/feeds/index.html",
            "user_agent": "Mozilla/5.0 AppleWebKit/537.36 (compatible; GPTBot/1.0)",
            "status_code": 200,
            "cache_hit": True,
        },
    )
    assert ok_hit.status_code == 201, ok_hit.text

    tel = client.get(
        f"/api/v1/clients/{temp_client_id}/edge/bot-telemetry?days=30",
        headers=_auth(tok),
    )
    assert tel.status_code == 200, tel.text
    tel_data = tel.json()
    assert tel_data["total_hits"] >= 1
    assert any(b["bot_name"] == "GPTBot" for b in tel_data["by_bot"])

    llms = client.get(
        f"/api/v1/clients/{temp_client_id}/edge/llms-txt",
        headers=_auth(tok),
    )
    assert llms.status_code == 200, llms.text
    llms_data = llms.json()
    assert llms_data["filename"] == "llms.txt"
    assert "# M11 Acme Co" in llms_data["content"]


def test_search_analytics_flags_synthetic_demo_data(client: TestClient, temp_client_id: str) -> None:
    """Without live Google connection, real sites report not_connected (never demo_seed) & enforce client ACL."""
    tok_a = _token(client, "user_a@test.com")
    tok_b = _token(client, "user_b@test.com")
    denied = client.get(
        f"/api/v1/clients/{temp_client_id}/analytics/search/summary?days=7",
        headers=_auth(tok_b),
    )
    assert denied.status_code == 403

    res = client.get(
        f"/api/v1/clients/{temp_client_id}/analytics/search/summary?days=7",
        headers=_auth(tok_a),
    )
    assert res.status_code == 200, res.text
    summary = res.json()
    assert summary["connected"] is False
    assert summary["is_synthetic"] is False
    assert summary["data_source"] == "not_connected"


def test_nightly_rollup_executes_without_schema_crash(client: TestClient) -> None:
    """DaemonScheduler.execute_task('nightly_rollup') delegates cleanly without SQL errors."""

    async def _run() -> dict[str, Any]:
        daemon = DaemonScheduler()
        async with async_session_factory() as db:
            res: dict[str, Any] = await daemon.execute_task("nightly_rollup", db)
            return res

    assert client.portal is not None
    result = client.portal.call(_run)
    assert result.get("task") == "nightly_rollup"
    assert "daily_metrics_rows" in result
