"""Unit & integration tests for Milestone 1 dry-run preview calculators and /activity endpoint."""

from __future__ import annotations

from collections.abc import Iterator

import psycopg2
import pytest
from fastapi.testclient import TestClient
from services.api.app.db import engine
from services.api.app.main import app
from services.api.tests.conftest import get_admin_dsn


@pytest.fixture(scope="module")
def client() -> Iterator[TestClient]:
    with TestClient(app) as c:
        yield c
        assert c.portal is not None
        c.portal.call(engine.dispose)


def _auth_headers(c: TestClient, email: str = "user_a@test.com") -> dict[str, str]:
    res = c.post("/api/v1/auth/dev-login", json={"email": email})
    assert res.status_code == 200
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def test_preview_dry_run_endpoints_compute_real_counts_without_mutating(
    client: TestClient,
    seed_test_tenants: None,
) -> None:
    headers = _auth_headers(client, "user_a@test.com")
    res = client.post(
        "/api/v1/clients",
        json={"name": "Preview Test Co", "primary_domain": "previewtest.example"},
        headers=headers,
    )
    assert res.status_code == 201
    cid = res.json()["id"]

    conn = psycopg2.connect(get_admin_dsn())
    conn.autocommit = True
    try:
        # 1. CSV import dry_run=true parses counts without inserting rows
        csv_payload = (
            "prompt,kind,funnel_stage,lead_intent_score\n"
            "Best CRM for B2B startups,ai_prompt,decision,90\n"
            "Best CRM for B2B startups,ai_prompt,decision,90\n"
            "How to evaluate CRM onboarding,ai_prompt,consideration,70\n"
        )
        csv_preview = client.post(
            f"/api/v1/clients/{cid}/prompts/import-csv?dry_run=true",
            json={"csv_text": csv_payload},
            headers=headers,
        )
        assert csv_preview.status_code == 200
        cdata = csv_preview.json()
        assert cdata["dry_run"] is True
        assert cdata["kind"] == "DO"
        assert cdata["counts"]["to_create"] == 2
        assert cdata["counts"]["duplicates"] == 1
        assert cdata["counts"]["current_active"] == 0

        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) FROM prompts WHERE client_id = %s", (cid,))
            assert cur.fetchone()[0] == 0

        # 2. Auto-calibrate dry_run=true rejects simulated baseline on non-demo, succeeds without mock baseline
        cal_blocked = client.post(
            f"/api/v1/clients/{cid}/onboarding/auto-calibrate?dry_run=true",
            json={"target_prompts": 25, "run_audit": True, "run_mock_baseline": True},
            headers=headers,
        )
        assert cal_blocked.status_code == 400

        cal_preview = client.post(
            f"/api/v1/clients/{cid}/onboarding/auto-calibrate?dry_run=true",
            json={"target_prompts": 25, "run_audit": True, "run_mock_baseline": False},
            headers=headers,
        )
        assert cal_preview.status_code == 200
        cal_data = cal_preview.json()
        assert cal_data["dry_run"] is True
        assert cal_data["counts"]["prompts_to_create"] == 25
        assert cal_data["counts"]["existing_prompts"] == 0
        assert cal_data["counts"]["simulated_baseline_runs"] == 0
        assert cal_data["publishes_externally"] is False

        # 3. Actually import 2 prompts, then preview live vs mock collection (mock allowed only on is_demo=true)
        real_import = client.post(
            f"/api/v1/clients/{cid}/prompts/import-csv",
            json={"csv_text": csv_payload},
            headers=headers,
        )
        assert real_import.status_code == 200
        assert real_import.json()["created"] == 2

        col_live = client.post(
            f"/api/v1/clients/{cid}/collection/run?dry_run=true",
            json={"mock": False},
            headers=headers,
        )
        assert col_live.status_code == 200
        col_data = col_live.json()
        assert col_data["counts"]["prompts_targeted"] == 2
        # With zero keys configured in isolated test env, runs_to_queue must be 0 and
        # both default engines must be listed under unavailable_engines.
        assert col_data["counts"]["runs_to_queue"] == 0
        assert col_data["estimated_api_calls"] == 0
        assert col_data["estimated_cost_usd"] == 0.0
        assert any("chatgpt" in u and "missing key" in u for u in col_data["unavailable_engines"])
        assert any("gemini" in u and "missing key" in u for u in col_data["unavailable_engines"])
        assert any("Will not run (missing key / no credits)" in w for w in col_data["warnings"])

        col_mock_blocked = client.post(
            f"/api/v1/clients/{cid}/collection/run?dry_run=true",
            json={"mock": True},
            headers=headers,
        )
        assert col_mock_blocked.status_code == 400

        with conn.cursor() as cur:
            cur.execute("UPDATE clients SET is_demo = TRUE WHERE id = %s", (cid,))
        try:
            col_mock = client.post(
                f"/api/v1/clients/{cid}/collection/run?dry_run=true",
                json={"mock": True},
                headers=headers,
            )
            assert col_mock.status_code == 200
            assert col_mock.json()["estimated_api_calls"] == 0
            assert col_mock.json()["estimated_cost_usd"] == 0.0
        finally:
            with conn.cursor() as cur:
                cur.execute("UPDATE clients SET is_demo = FALSE WHERE id = %s", (cid,))

        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) FROM answers WHERE client_id = %s", (cid,))
            assert cur.fetchone()[0] == 0

        # 4. Audit, Research, Search Sync, Refresh Scan, Outreach Discover dry runs
        audit_pre = client.post(
            f"/api/v1/clients/{cid}/audits?dry_run=true",
            json={},
            headers=headers,
        )
        assert audit_pre.status_code == 200
        assert audit_pre.json()["action_key"] == "audit.start"

        res_pre = client.post(
            f"/api/v1/clients/{cid}/research/generate?dry_run=true",
            json={"limit": 10},
            headers=headers,
        )
        assert res_pre.status_code == 200
        assert res_pre.json()["kind"] == "DRAFT"
        assert res_pre.json()["counts"]["max_candidates"] == 10

        sync_pre = client.post(
            f"/api/v1/clients/{cid}/analytics/search/sync-now?days=14&dry_run=true",
            json={},
            headers=headers,
        )
        assert sync_pre.status_code == 200
        assert "Synthetic" in str(sync_pre.json()["counts"]["source_mode"])

        scan_pre = client.post(
            f"/api/v1/clients/{cid}/refresh/scan?dry_run=true",
            headers=headers,
        )
        assert scan_pre.status_code == 200
        assert scan_pre.json()["action_key"] == "refresh.scan"

        disc_pre = client.post(
            f"/api/v1/clients/{cid}/outreach/discover?dry_run=true",
            headers=headers,
        )
        assert disc_pre.status_code == 200
        assert disc_pre.json()["action_key"] == "outreach.discover"
    finally:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM clients WHERE id = %s", (cid,))
        conn.close()


def test_admin_previews_and_client_activity_endpoint(
    client: TestClient,
    seed_test_tenants: None,
) -> None:
    headers = _auth_headers(client, "user_a@test.com")
    res = client.post(
        "/api/v1/clients",
        json={"name": "Activity Co", "primary_domain": "activityco.example"},
        headers=headers,
    )
    assert res.status_code == 201
    cid = res.json()["id"]

    conn = psycopg2.connect(get_admin_dsn())
    conn.autocommit = True
    try:
        reparse_pre = client.post(
            "/api/v1/admin/reparse?dry_run=true",
            json={"client_id": cid},
            headers=headers,
        )
        assert reparse_pre.status_code == 200
        assert reparse_pre.json()["counts"]["answers_to_reparse"] == 0
        assert reparse_pre.json()["estimated_cost_usd"] == 0.0

        prune_pre = client.post(
            "/api/v1/admin/maintenance/prune?dry_run=true",
            json={"client_id": cid},
            headers=headers,
        )
        assert prune_pre.status_code == 200
        assert prune_pre.json()["reversible"] is False

        real_reparse = client.post(
            "/api/v1/admin/reparse",
            json={"client_id": cid},
            headers=headers,
        )
        assert real_reparse.status_code == 200

        act = client.get(f"/api/v1/clients/{cid}/activity", headers=headers)
        assert act.status_code == 200
        body = act.json()
        assert body["client_id"] == cid
        assert any(item["source"] == "audit_log" for item in body["items"])

        # Cross-tenant isolation on /activity
        headers_b = _auth_headers(client, "user_b@test.com")
        act_b = client.get(f"/api/v1/clients/{cid}/activity", headers=headers_b)
        assert act_b.status_code == 403
    finally:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM clients WHERE id = %s", (cid,))
        conn.close()


def test_collection_preview_counts_only_available_engines_and_lists_unavailable(
    client: TestClient,
    seed_test_tenants: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Preview counts only configured, credit-available engines and lists missing-key / no-credits separately."""
    from services.api.app.config import settings

    headers = _auth_headers(client, "user_a@test.com")
    res = client.post(
        "/api/v1/clients",
        json={"name": "Preview Engine Filter Co", "primary_domain": "enginefilter.example"},
        headers=headers,
    )
    assert res.status_code == 201
    cid = res.json()["id"]

    conn = psycopg2.connect(get_admin_dsn())
    conn.autocommit = True
    try:
        pr = client.post(
            f"/api/v1/clients/{cid}/prompts",
            headers=headers,
            json={
                "text": "Best compliance platform for SaaS?",
                "engines": ["chatgpt", "gemini", "perplexity"],
            },
        )
        assert pr.status_code == 201
        pid = pr.json()["id"]

        # Configure OpenAI + Gemini keys, leave Perplexity missing, and record a 402 no-credits failure on Gemini
        monkeypatch.setattr(settings, "openai_api_key", "sk-test-available")
        monkeypatch.setattr(settings, "gemini_api_key", "gm-test-depleted")
        monkeypatch.setattr(settings, "perplexity_api_key", "")
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO answers (client_id, prompt_id, engine, mode, run_index, status, error, collected_at)
                VALUES (%s, %s, 'gemini', 'api', 99, 'failed',
                        'HTTP 402: {"error":{"code":402,"message":"Your prepayment credits are depleted","status":"RESOURCE_EXHAUSTED"}}',
                        now())
                """,
                (cid, pid),
            )

        prev = client.post(
            f"/api/v1/clients/{cid}/collection/run?dry_run=true",
            json={"mock": False},
            headers=headers,
        )
        assert prev.status_code == 200, prev.text
        data = prev.json()

        # Only chatgpt (k=3 runs) is counted; gemini (no credits) & perplexity (missing key) excluded
        assert data["counts"]["engines"] == 1
        assert data["counts"]["runs_to_queue"] == 3
        assert data["estimated_api_calls"] == 3
        assert data["estimated_cost_usd"] == round(3 * settings.engine_price_chatgpt_usd, 4)
        assert any("gemini" in u and "no credits" in u for u in data["unavailable_engines"])
        assert any("perplexity" in u and "missing key" in u for u in data["unavailable_engines"])
        assert all("chatgpt" not in u for u in data["unavailable_engines"])
        assert any("Will not run (missing key / no credits)" in w for w in data["warnings"])
    finally:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM clients WHERE id = %s", (cid,))
        conn.close()
