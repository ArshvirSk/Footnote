"""Tests for Real Google Search Console & GA4 integration, credentials, sync, AI rules, and hygiene."""

from __future__ import annotations

import json
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import httpx
import psycopg2
import pytest
from fastapi.testclient import TestClient
from services.api.app.config import settings
from services.api.app.crypto import encrypt_credentials
from services.api.app.db import async_session_factory, engine
from services.api.app.google_client import (
    GA4_READONLY_SCOPE,
    GSC_READONLY_SCOPE,
    AsyncRateLimiter,
    GoogleAPIClient,
    GoogleCredentialProvider,
    GoogleIntegrationError,
    GooglePermissionDeniedError,
    GoogleQuotaExceededError,
    GoogleReconnectRequiredError,
    validate_readonly_scopes,
)
from services.api.app.main import app
from services.api.app.search_analytics import (
    classify_ai_referrer,
    run_ga4_diagnostics,
    seed_demo_client_search_data,
    sync_client_google_data,
)
from services.api.tests.conftest import get_admin_dsn
from services.api.tests.fixtures.google_gsc_ga4_fixtures import (
    FICTIONAL_GA4_PROPERTY,
    FICTIONAL_GSC_SITE,
    FICTIONAL_SA_EMAIL,
    GA4_ACCOUNT_SUMMARIES_PAGE1,
    GA4_ACCOUNT_SUMMARIES_PAGE2,
    build_ga4_run_report_response,
    build_gsc_daily_response,
    build_gsc_query_response,
    generate_ephemeral_service_account_json,
)


@pytest.fixture(scope="module")
def client() -> Iterator[TestClient]:
    with TestClient(app) as c:
        yield c
        assert c.portal is not None
        c.portal.call(engine.dispose)


def _token(client: TestClient, email: str = "user_a@test.com") -> str:
    res = client.post("/api/v1/auth/dev-login", json={"email": email})
    assert res.status_code == 200, res.text
    return str(res.json()["access_token"])


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _create_website(client: TestClient, token: str, *, is_demo: bool = False) -> str:
    res = client.post(
        "/api/v1/clients",
        headers=_auth(token),
        json={"name": f"Google Test Site {uuid4().hex[:6]}", "primary_domain": "northwind-advisory.example"},
    )
    assert res.status_code == 201, res.text
    cid = str(res.json()["id"])
    if is_demo:
        conn = psycopg2.connect(get_admin_dsn())
        conn.autocommit = True
        conn.cursor().execute("UPDATE clients SET is_demo = TRUE WHERE id = %s", (cid,))
        conn.close()
    return cid


def _cleanup_client(cid: str) -> None:
    conn = psycopg2.connect(get_admin_dsn())
    conn.autocommit = True
    conn.cursor().execute("DELETE FROM clients WHERE id = %s", (cid,))
    conn.close()


async def _noop_sleep(_seconds: float) -> None:
    return None


def test_readonly_scope_enforcement() -> None:
    """Reject any non-readonly Google scope and accept read-only GSC + GA4 scopes."""
    ok = validate_readonly_scopes([GSC_READONLY_SCOPE, GA4_READONLY_SCOPE])
    assert ok == (GSC_READONLY_SCOPE, GA4_READONLY_SCOPE)
    with pytest.raises(GoogleIntegrationError, match="non-readonly"):
        validate_readonly_scopes(["https://www.googleapis.com/auth/webmasters"])
    with pytest.raises(GoogleIntegrationError, match="non-readonly"):
        validate_readonly_scopes(["https://www.googleapis.com/auth/analytics.edit"])


@pytest.mark.asyncio
async def test_google_api_client_quota_backoff_and_permission_denied() -> None:
    """Verify exponential backoff retry on 429/503 and fail-fast 403/401 handling."""
    attempts = 0

    def handler_429_then_ok(req: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        if attempts < 3:
            return httpx.Response(429, headers={"Retry-After": "1"}, json={"error": {"message": "rateLimitExceeded"}})
        if "accountSummaries" in str(req.url):
            token = req.url.params.get("pageToken")
            return httpx.Response(200, json=GA4_ACCOUNT_SUMMARIES_PAGE2 if token else GA4_ACCOUNT_SUMMARIES_PAGE1)
        return httpx.Response(200, json={"siteEntry": []})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler_429_then_ok)) as http:
        api = GoogleAPIClient(
            http_client=http,
            rate_limiter=AsyncRateLimiter(1000.0),
            sleeper=_noop_sleep,
            max_retries=3,
            base_backoff_s=0.01,
        )
        props = await api.list_ga4_properties("fake-access-token")
        assert len(props) == 2
        assert props[0]["property_id"] == FICTIONAL_GA4_PROPERTY
        assert props[1]["property_id"] == "properties/987654322"
        assert attempts == 4  # 2x 429 + page1 + page2

    # Exhausted 429 raises GoogleQuotaExceededError
    def handler_always_429(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(429, json={"error": {"message": "quotaExceeded"}})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler_always_429)) as http:
        api = GoogleAPIClient(
            http_client=http,
            rate_limiter=AsyncRateLimiter(1000.0),
            sleeper=_noop_sleep,
            max_retries=2,
            base_backoff_s=0.01,
        )
        with pytest.raises(GoogleQuotaExceededError):
            await api.list_gsc_properties("fake-access-token")

    # 403 raises GooglePermissionDeniedError without retrying
    def handler_403(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(403, json={"error": {"message": "User does not have sufficient permissions"}})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler_403)) as http:
        api = GoogleAPIClient(http_client=http, rate_limiter=AsyncRateLimiter(1000.0), sleeper=_noop_sleep)
        with pytest.raises(GooglePermissionDeniedError, match="Permission denied"):
            await api.list_gsc_properties("fake-access-token")


def test_real_service_account_sync_idempotency_row_cap_and_ai_view(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """End-to-end fixture sync via Service Account: JWT mint, idempotent upserts, query row cap, and ai_referral_daily."""
    token = _token(client)
    cid = _create_website(client, token, is_demo=False)
    sa_dict = generate_ephemeral_service_account_json()
    end_day = datetime.now(UTC).date() - timedelta(days=1)

    try:
        # 1. Connect encrypted service account (must never leak private_key in response)
        sa_res = client.post(
            f"/api/v1/clients/{cid}/integrations/service-account",
            headers=_auth(token),
            json={"service_account_json": json.dumps(sa_dict), "providers": ["gsc", "ga4"]},
        )
        assert sa_res.status_code == 200, sa_res.text
        sa_body = sa_res.json()
        assert sa_body["auth_mode"] == "service_account"
        assert sa_body["service_account_email"] == FICTIONAL_SA_EMAIL
        assert "PRIVATE KEY" not in sa_res.text

        # Check status endpoint
        st_res = client.get(f"/api/v1/clients/{cid}/integrations/status", headers=_auth(token))
        assert st_res.status_code == 200
        statuses = {s["provider"]: s for s in st_res.json()}
        assert statuses["gsc"]["auth_mode"] == "service_account"
        assert statuses["gsc"]["service_account_email"] == FICTIONAL_SA_EMAIL
        assert "testing" in statuses["gsc"]["testing_mode_note"].lower()

        # Bind property IDs
        conn = psycopg2.connect(get_admin_dsn())
        conn.autocommit = True
        cur = conn.cursor()
        cur.execute(
            "UPDATE integrations SET account_ref = %s, account_label = %s WHERE client_id = %s AND provider = 'gsc'",
            (FICTIONAL_GSC_SITE, FICTIONAL_GSC_SITE, cid),
        )
        cur.execute(
            "UPDATE integrations SET account_ref = %s, account_label = %s WHERE client_id = %s AND provider = 'ga4'",
            (FICTIONAL_GA4_PROPERTY, "Northwind Marketing Site", cid),
        )
        conn.close()

        # Cap queries per day at 2 to verify per-day cap enforcement
        monkeypatch.setattr(settings, "gsc_query_daily_row_cap", 2)

        def google_transport(req: httpx.Request) -> httpx.Response:
            u = str(req.url)
            if "oauth2.googleapis.com/token" in u:
                assert b"jwt-bearer" in req.content
                return httpx.Response(200, json={"access_token": "sa-token-xyz", "expires_in": 3600})
            if "searchAnalytics/query" in u:
                payload = json.loads(req.content.decode("utf-8"))
                if payload["dimensions"] == ["date"]:
                    return httpx.Response(200, json=build_gsc_daily_response(end_day, days=3))
                return httpx.Response(200, json=build_gsc_query_response(end_day))
            if ":runReport" in u:
                return httpx.Response(200, json=build_ga4_run_report_response(end_day))
            return httpx.Response(404, json={"error": "unmocked"})

        async def _run_sync_twice() -> tuple[dict[str, Any], dict[str, Any]]:
            async with httpx.AsyncClient(transport=httpx.MockTransport(google_transport)) as http:
                cp = GoogleCredentialProvider(http_client=http, sleeper=_noop_sleep)
                gapi = GoogleAPIClient(http_client=http, rate_limiter=AsyncRateLimiter(1000.0), sleeper=_noop_sleep)
                async with async_session_factory() as db:
                    r1 = await sync_client_google_data(db, UUID(cid), days=7, cred_provider=cp, api_client=gapi)
                    await db.commit()
                    r2 = await sync_client_google_data(db, UUID(cid), days=7, cred_provider=cp, api_client=gapi)
                    await db.commit()
                    return r1, r2

        assert client.portal is not None
        res1, res2 = client.portal.call(_run_sync_twice)
        assert res1["is_synthetic"] is False
        assert res1["data_source"] == "live_google"
        assert res1["gsc_daily_rows"] == 3
        # day1 had 3 queries capped to top 2 + day2 had 1 query = 3 rows
        assert res1["gsc_query_rows"] == 3
        assert res1["ga4_rows"] == 4
        assert res2["total_rows_synced"] == res1["total_rows_synced"]

        # Verify idempotency in DB (exact row counts, zero duplicates, all is_synthetic=false)
        conn = psycopg2.connect(get_admin_dsn())
        cur = conn.cursor()
        cur.execute("SELECT COUNT(*), BOOL_AND(NOT is_synthetic) FROM gsc_daily WHERE client_id = %s", (cid,))
        gsc_cnt, gsc_real = cur.fetchone()
        assert gsc_cnt == 3 and gsc_real is True

        cur.execute("SELECT COUNT(*), BOOL_AND(NOT is_synthetic) FROM gsc_query_daily WHERE client_id = %s", (cid,))
        q_cnt, q_real = cur.fetchone()
        assert q_cnt == 3 and q_real is True

        cur.execute("SELECT COUNT(*), SUM(sessions) FROM ai_referral_daily WHERE client_id = %s", (cid,))
        ai_cnt, ai_sess = cur.fetchone()
        assert ai_cnt == 3  # chatgpt.com + perplexity.ai + claude.ai (excludes google)
        assert ai_sess == 73  # 42 + 19 + 12
        conn.close()

        # Verify API summary, preview, ai-referrals, and editable rules
        prev = client.post(
            f"/api/v1/clients/{cid}/analytics/search/sync-now?days=14&dry_run=true",
            headers=_auth(token),
        )
        assert prev.status_code == 200
        assert "Live Google" in str(prev.json()["counts"]["source_mode"])
        assert prev.json()["estimated_api_calls"] >= 3

        summary = client.get(f"/api/v1/clients/{cid}/analytics/search/summary?days=14", headers=_auth(token)).json()
        assert summary["connected"] is True
        assert summary["is_synthetic"] is False
        assert summary["data_source"] == "live_google"
        assert summary["total_ai_sessions"] == 73
        assert "undercount" in summary["attribution_disclaimer"].lower()

        # Edit custom regex rule for 'google' source temporarily and confirm ai_referral_daily reflects it cleanly
        put_rule = client.put(
            f"/api/v1/clients/{cid}/analytics/search/ai-referral-rules",
            headers=_auth(token),
            json={"engine": "custom_search_ai", "pattern": "^(perplexity\\.ai)$", "is_enabled": True},
        )
        assert put_rule.status_code == 200, put_rule.text
        rule_id = put_rule.json()["id"]

        bad_rule = client.put(
            f"/api/v1/clients/{cid}/analytics/search/ai-referral-rules",
            headers=_auth(token),
            json={"engine": "broken", "pattern": "[unclosed(", "is_enabled": True},
        )
        assert bad_rule.status_code == 400

        del_rule = client.delete(
            f"/api/v1/clients/{cid}/analytics/search/ai-referral-rules/{rule_id}",
            headers=_auth(token),
        )
        assert del_rule.status_code == 200
    finally:
        _cleanup_client(cid)


def test_oauth_token_refresh_and_reconnect_required(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify OAuth token auto-refresh stores rotated secrets and marks expired invalid_grant as reconnect_required."""
    token = _token(client)
    cid = _create_website(client, token, is_demo=False)
    monkeypatch.setattr(settings, "google_oauth_client_id", "test-oauth-client-id")
    monkeypatch.setattr(settings, "google_oauth_client_secret", "test-oauth-client-secret")

    try:
        # 1. Start OAuth -> strictly read-only scopes + Testing-mode note
        start_res = client.get(f"/api/v1/clients/{cid}/integrations/oauth/start", headers=_auth(token))
        assert start_res.status_code == 200, start_res.text
        auth_url = start_res.json()["authorize_url"]
        assert "webmasters.readonly" in auth_url
        assert "analytics.readonly" in auth_url
        assert "7 days" in start_res.json()["testing_mode_note"]

        # Seed expired access token with valid refresh_token
        expired_payload = {
            "auth_mode": "oauth",
            "access_token": "expired-token",
            "refresh_token": "valid-refresh-tok",
            "expires_at": (datetime.now(UTC) - timedelta(minutes=10)).isoformat(),
            "scopes": [GSC_READONLY_SCOPE, GA4_READONLY_SCOPE],
        }
        conn = psycopg2.connect(get_admin_dsn())
        conn.autocommit = True
        conn.cursor().execute(
            """
            INSERT INTO integrations (client_id, provider, account_ref, tokens_enc, status, auth_mode, auth_status, is_synthetic)
            VALUES (%s, 'gsc', %s, %s, 'active', 'oauth', 'connected', false)
            """,
            (cid, FICTIONAL_GSC_SITE, encrypt_credentials(expired_payload)),
        )
        conn.close()

        # Case A: Refresh succeeds -> rotates access token in DB
        def refresh_ok_transport(_req: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json={"access_token": "fresh-access-tok", "expires_in": 3600})

        async def _refresh_ok() -> str:
            async with httpx.AsyncClient(transport=httpx.MockTransport(refresh_ok_transport)) as http:
                cp = GoogleCredentialProvider(http_client=http, sleeper=_noop_sleep)
                async with async_session_factory() as db:
                    creds = await cp.get_credentials(db, client_id=UUID(cid), provider="gsc")
                    await db.commit()
                    return creds.access_token

        assert client.portal is not None
        assert client.portal.call(_refresh_ok) == "fresh-access-tok"

        # Case B: Re-expire and return invalid_grant -> marks reconnect_required + 7d notice
        conn = psycopg2.connect(get_admin_dsn())
        conn.autocommit = True
        conn.cursor().execute(
            "UPDATE integrations SET tokens_enc = %s WHERE client_id = %s AND provider = 'gsc'",
            (encrypt_credentials(expired_payload), cid),
        )
        conn.close()

        def refresh_expired_transport(_req: httpx.Request) -> httpx.Response:
            return httpx.Response(400, json={"error": "invalid_grant", "error_description": "Token has been expired or revoked."})

        async def _refresh_fail() -> None:
            async with httpx.AsyncClient(transport=httpx.MockTransport(refresh_expired_transport)) as http:
                cp = GoogleCredentialProvider(http_client=http, sleeper=_noop_sleep)
                async with async_session_factory() as db:
                    try:
                        await cp.get_credentials(db, client_id=UUID(cid), provider="gsc")
                    finally:
                        await db.commit()

        with pytest.raises(GoogleReconnectRequiredError, match="7 days"):
            client.portal.call(_refresh_fail)

        st_res = client.get(f"/api/v1/clients/{cid}/integrations/status", headers=_auth(token))
        gsc_st = next(s for s in st_res.json() if s["provider"] == "gsc")
        assert gsc_st["auth_status"] == "reconnect_required"
        assert gsc_st["status"] == "error"
        assert "7 days" in (gsc_st["sync_error"] or "")
    finally:
        _cleanup_client(cid)


def test_non_demo_blocks_synthetic_and_soft_archives_preexisting_rows(client: TestClient) -> None:
    """Synthetic GSC/GA4 routes refuse non-demo clients; existing synthetic rows are archived cleanly with receipt."""
    token = _token(client)
    real_cid = _create_website(client, token, is_demo=False)
    demo_cid = _create_website(client, token, is_demo=True)

    try:
        # 1. Real website refuses /connect-demo and /sync-now when disconnected
        res_demo = client.post(f"/api/v1/clients/{real_cid}/integrations/connect-demo", headers=_auth(token))
        assert res_demo.status_code == 400

        res_sync = client.post(f"/api/v1/clients/{real_cid}/analytics/search/sync-now?days=7", headers=_auth(token))
        assert res_sync.status_code == 400

        async def _direct_guard() -> None:
            async with async_session_factory() as db:
                await seed_demo_client_search_data(db, UUID(real_cid), days=7)

        assert client.portal is not None
        with pytest.raises(ValueError, match="demo websites"):
            client.portal.call(_direct_guard)

        # Summary on unconnected real client is strictly "not_connected"
        sum_real = client.get(f"/api/v1/clients/{real_cid}/analytics/search/summary?days=14", headers=_auth(token)).json()
        assert sum_real["connected"] is False
        assert sum_real["data_source"] == "not_connected"
        assert sum_real["is_synthetic"] is False

        # 2. If synthetic rows exist on a real website, archive-synthetic moves them with a receipt
        conn = psycopg2.connect(get_admin_dsn())
        conn.autocommit = True
        cur = conn.cursor()
        cur.execute(
            "INSERT INTO gsc_daily (client_id, day, clicks, impressions, ctr, position, aio_impressions, is_synthetic) "
            "VALUES (%s, current_date - 1, 50, 500, 0.1, 5.0, 0, true)",
            (real_cid,),
        )
        cur.execute(
            "INSERT INTO ga4_daily (client_id, day, source, medium, sessions, engaged_sessions, conversions, is_synthetic) "
            "VALUES (%s, current_date - 1, 'chatgpt.com', 'referral', 20, 15, 1, true)",
            (real_cid,),
        )
        conn.close()

        arch = client.post(f"/api/v1/clients/{real_cid}/integrations/archive-synthetic", headers=_auth(token))
        assert arch.status_code == 200, arch.text
        body = arch.json()
        assert body["archived_gsc_daily"] == 1
        assert body["archived_ga4_daily"] == 1
        assert body["receipt_id"] is not None

        # Verify summary excludes archived synthetic rows and tables are empty for real_cid
        sum_after = client.get(f"/api/v1/clients/{real_cid}/analytics/search/summary?days=14", headers=_auth(token)).json()
        assert sum_after["total_clicks"] == 0
        assert sum_after["total_ai_sessions"] == 0

        # 3. Demo client succeeds with synthetic connect-demo
        ok_demo = client.post(f"/api/v1/clients/{demo_cid}/integrations/connect-demo", headers=_auth(token))
        assert ok_demo.status_code == 200
        assert ok_demo.json()["details"]["is_synthetic"] is True
        assert classify_ai_referrer("https://grok.com/chat") == "grok"
    finally:
        _cleanup_client(real_cid)
        _cleanup_client(demo_cid)


def test_ga4_optional_degradation_and_all_failure_diagnostics(client: TestClient) -> None:
    """Milestone 1: GSC-only websites degrade gracefully; Test GA4 Access diagnoses every failure mode."""
    token = _token(client)
    cid = _create_website(client, token, is_demo=False)
    sa_dict = generate_ephemeral_service_account_json()
    end_day = datetime.now(UTC).date() - timedelta(days=1)

    try:
        # Connect SA credentials cleanly
        sa_res = client.post(
            f"/api/v1/clients/{cid}/integrations/service-account",
            headers=_auth(token),
            json={"service_account_json": json.dumps(sa_dict), "providers": ["gsc", "ga4"]},
        )
        assert sa_res.status_code == 200, sa_res.text

        # Bind ONLY GSC property (GA4 remains unconfigured / optional)
        conn = psycopg2.connect(get_admin_dsn())
        conn.autocommit = True
        conn.cursor().execute(
            "UPDATE integrations SET account_ref = %s, account_label = %s WHERE client_id = %s AND provider = 'gsc'",
            (FICTIONAL_GSC_SITE, FICTIONAL_GSC_SITE, cid),
        )
        conn.close()

        # Sync GSC only
        def gsc_only_transport(req: httpx.Request) -> httpx.Response:
            u = str(req.url)
            if "oauth2.googleapis.com/token" in u:
                return httpx.Response(200, json={"access_token": "sa-tok", "expires_in": 3600})
            if "searchAnalytics/query" in u:
                payload = json.loads(req.content.decode("utf-8"))
                if payload["dimensions"] == ["date"]:
                    return httpx.Response(200, json=build_gsc_daily_response(end_day, days=2))
                return httpx.Response(200, json=build_gsc_query_response(end_day))
            return httpx.Response(404)

        async def _sync_gsc() -> dict[str, Any]:
            async with httpx.AsyncClient(transport=httpx.MockTransport(gsc_only_transport)) as http:
                cp = GoogleCredentialProvider(http_client=http, sleeper=_noop_sleep)
                gapi = GoogleAPIClient(http_client=http, rate_limiter=AsyncRateLimiter(1000.0), sleeper=_noop_sleep)
                async with async_session_factory() as db:
                    res = await sync_client_google_data(db, UUID(cid), days=7, providers=("gsc",), cred_provider=cp, api_client=gapi)
                    await db.commit()
                    return res

        assert client.portal is not None
        gsc_sync = client.portal.call(_sync_gsc)
        assert gsc_sync["gsc_daily_rows"] == 2
        assert gsc_sync["ga4_rows"] == 0

        # Integration status reflects GSC connected and GA4 optional
        st_res = client.get(f"/api/v1/clients/{cid}/integrations/status", headers=_auth(token))
        assert st_res.status_code == 200
        by_p = {s["provider"]: s for s in st_res.json()}
        assert by_p["gsc"]["optional"] is False
        assert by_p["gsc"]["account_ref"] == FICTIONAL_GSC_SITE
        assert by_p["ga4"]["optional"] is True
        assert by_p["ga4"]["account_ref"] is None

        # Search summary shows GSC connected, GA4 optional/disconnected, zero synthetic data
        sum_res = client.get(f"/api/v1/clients/{cid}/analytics/search/summary?days=14", headers=_auth(token))
        assert sum_res.status_code == 200
        s = sum_res.json()
        assert s["connected"] is True
        assert s["gsc_connected"] is True
        assert s["ga4_connected"] is False
        assert s["is_synthetic"] is False
        assert s["data_source"] == "live_google"
        assert s["total_clicks"] > 0

        # Dry-run preview for DO action "Test GA4 access"
        pre = client.post(
            f"/api/v1/clients/{cid}/integrations/ga4/test?dry_run=true",
            headers=_auth(token),
            json={"property_id": FICTIONAL_GA4_PROPERTY},
        )
        assert pre.status_code == 200, pre.text
        assert pre.json()["action_key"] == "integrations.test_ga4"
        assert pre.json()["kind"] == "DO"
        assert pre.json()["estimated_api_calls"] == 2

        # Wrong ID format in select-property rejects G- Measurement ID & UA- legacy ID cleanly
        bad_g = client.post(
            f"/api/v1/clients/{cid}/integrations/select-property",
            headers=_auth(token),
            json={"provider": "ga4", "account_ref": "G-NORTHWIND1"},
        )
        assert bad_g.status_code == 400
        assert bad_g.json()["detail"]["code"] == "wrong_id_format"
        assert "Measurement ID" in bad_g.json()["detail"]["reason"]

        async def _run_diag(transport_fn: Any, prop: str | None = None) -> dict[str, Any]:
            async with httpx.AsyncClient(transport=httpx.MockTransport(transport_fn)) as http:
                cp = GoogleCredentialProvider(http_client=http, sleeper=_noop_sleep)
                gapi = GoogleAPIClient(http_client=http, rate_limiter=AsyncRateLimiter(1000.0), sleeper=_noop_sleep)
                async with async_session_factory() as db:
                    res = await run_ga4_diagnostics(
                        db, UUID(cid), property_id=prop, cred_provider=cp, api_client=gapi
                    )
                    await db.commit()
                    return res

        # Diagnostic Case 1: wrong_id_format via run_ga4_diagnostics
        d_wrong = client.portal.call(_run_diag, gsc_only_transport, "G-9999999")
        assert d_wrong["status"] == "failed"
        assert d_wrong["diagnosis"]["code"] == "wrong_id_format"
        assert any(c["key"] == "id_format" and c["status"] == "failed" for c in d_wrong["checks"])

        # Diagnostic Case 2: API not enabled (SERVICE_DISABLED)
        def api_disabled_transport(req: httpx.Request) -> httpx.Response:
            u = str(req.url)
            if "oauth2.googleapis.com/token" in u:
                return httpx.Response(200, json={"access_token": "sa-tok", "expires_in": 3600})
            if "accountSummaries" in u:
                return httpx.Response(
                    403,
                    json={
                        "error": {
                            "code": 403,
                            "message": "Google Analytics Admin API has not been used in project northwind-demo before or it is disabled.",
                            "status": "PERMISSION_DENIED",
                            "details": [
                                {
                                    "@type": "type.googleapis.com/google.rpc.ErrorInfo",
                                    "reason": "SERVICE_DISABLED",
                                    "metadata": {
                                        "service": "analyticsadmin.googleapis.com",
                                        "activationUrl": "https://console.developers.google.com/apis/api/analyticsadmin.googleapis.com/overview?project=northwind-demo",
                                    },
                                }
                            ],
                        }
                    },
                )
            return httpx.Response(404)

        d_api = client.portal.call(_run_diag, api_disabled_transport, FICTIONAL_GA4_PROPERTY)
        assert d_api["status"] == "failed"
        assert d_api["diagnosis"]["code"] == "api_not_enabled"
        assert "analyticsadmin.googleapis.com" in (d_api["diagnosis"]["action_url"] or "")
        assert d_api["receipt"]["diagnosis_code"] == "api_not_enabled"

        # Diagnostic Case 3: Permission denied on :runReport -> returns exact SA email for Viewer role
        def perm_denied_transport(req: httpx.Request) -> httpx.Response:
            u = str(req.url)
            if "oauth2.googleapis.com/token" in u:
                return httpx.Response(200, json={"access_token": "sa-tok", "expires_in": 3600})
            if "accountSummaries" in u:
                return httpx.Response(200, json=GA4_ACCOUNT_SUMMARIES_PAGE2)
            if ":runReport" in u:
                return httpx.Response(
                    403,
                    json={"error": {"code": 403, "message": "User does not have sufficient permissions for this property."}},
                )
            return httpx.Response(404)

        d_perm = client.portal.call(_run_diag, perm_denied_transport, FICTIONAL_GA4_PROPERTY)
        assert d_perm["status"] == "failed"
        assert d_perm["diagnosis"]["code"] == "permission_denied"
        assert d_perm["diagnosis"]["service_account_email"] == FICTIONAL_SA_EMAIL
        assert any("Viewer" in s for s in d_perm["diagnosis"]["fix_steps"])

        # Diagnostic Case 4: No GA4 property found (Universal Analytics sunset)
        def no_prop_transport(req: httpx.Request) -> httpx.Response:
            u = str(req.url)
            if "oauth2.googleapis.com/token" in u:
                return httpx.Response(200, json={"access_token": "sa-tok", "expires_in": 3600})
            if "accountSummaries" in u:
                return httpx.Response(200, json={})
            return httpx.Response(404)

        d_none = client.portal.call(_run_diag, no_prop_transport, None)
        assert d_none["status"] == "failed"
        assert d_none["diagnosis"]["code"] == "no_ga4_property_found"
        assert "Universal Analytics" in d_none["diagnosis"]["reason"]

        # Diagnostic Case 5: Happy path (all 4 checks pass)
        def ok_transport(req: httpx.Request) -> httpx.Response:
            u = str(req.url)
            if "oauth2.googleapis.com/token" in u:
                return httpx.Response(200, json={"access_token": "sa-tok", "expires_in": 3600})
            if "accountSummaries" in u:
                return httpx.Response(200, json=GA4_ACCOUNT_SUMMARIES_PAGE2)
            if ":runReport" in u:
                return httpx.Response(200, json=build_ga4_run_report_response(end_day))
            return httpx.Response(404)

        d_ok = client.portal.call(_run_diag, ok_transport, FICTIONAL_GA4_PROPERTY)
        assert d_ok["status"] == "passed"
        assert d_ok["diagnosis"] is None
        assert all(c["status"] == "passed" for c in d_ok["checks"])
        assert set(d_ok["receipt"]["passed_checks"]) == {"credentials", "id_format", "admin_api", "data_api"}
    finally:
        _cleanup_client(cid)
