"""Milestone 5 tests: Sentry PII scrubbing, request logs, cost circuit breakers, metrics, retention, export & delete."""

from __future__ import annotations

import csv
import io
import json
import shutil
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import psycopg2
import pytest
from fastapi.testclient import TestClient
from services.api.app.config import settings
from services.api.app.db import engine
from services.api.app.main import app
from services.api.app.observability import extract_client_id_from_request_path, scrub_sentry_event
from services.api.app.storage import storage_service
from services.api.tests.conftest import get_admin_dsn
from services.workers.app.feeds_builder import FEEDS_BUILD_BASE
from services.workers.app.worker import schedule_collection


def test_sentry_event_scrubs_pii_headers_and_tokens() -> None:
    raw = {
        "message": "Error for alice@example.com using Bearer my_secret_bearer_token_value",
        "user": {"id": "u-1", "email": "alice@example.com", "ip_address": "198.51.100.7"},
        "request": {
            "headers": {
                "Authorization": "Bearer secret_abc_1234567890",
                "Cookie": "footnote_refresh=xyz",
                "X-CSRF-Token": "csrf_val",
                "User-Agent": "FootnoteTest/1.0",
            },
            "cookies": {"footnote_access": "jwt"},
            "data": {"email": "bob@example.com", "password": "SuperPassword123"},
        },
        "extra": {"dsn": "postgresql://postgres:secretpw@db.example.com:5432/footnote"},
    }
    cleaned = scrub_sentry_event(raw)
    serialized = json.dumps(cleaned)

    assert cleaned["user"]["id"] == "u-1"
    assert cleaned["user"]["email"] == "[REDACTED]"
    assert cleaned["user"]["ip_address"] == "[REDACTED]"
    assert "alice@example.com" not in serialized
    assert "bob@example.com" not in serialized
    assert "SuperPassword123" not in serialized
    assert "secretpw" not in serialized
    assert "my_secret_bearer_token_value" not in serialized
    assert "footnote_refresh=xyz" not in serialized
    assert cleaned["request"]["headers"]["User-Agent"] == "FootnoteTest/1.0"


def test_request_id_header_and_client_id_extraction() -> None:
    assert (
        extract_client_id_from_request_path("/api/v1/clients/30000000-0000-0000-0000-000000000001/setup")
        == "30000000-0000-0000-0000-000000000001"
    )
    assert (
        extract_client_id_from_request_path("/api/v1/portal/dashboard", "30000000-0000-0000-0000-000000000001")
        == "30000000-0000-0000-0000-000000000001"
    )

    with TestClient(app) as client:
        resp = client.get("/health", headers={"X-Request-Id": "req-m5-trace-01"})
        assert resp.status_code == 200
        assert resp.headers.get("X-Request-Id") == "req-m5-trace-01"
        client.portal.call(engine.dispose)  # type: ignore[union-attr]


def _make_org_user_client(role: str = "owner") -> tuple[str, str, str, str]:
    conn = psycopg2.connect(get_admin_dsn())
    conn.autocommit = True
    cur = conn.cursor()
    org_id = str(uuid4())
    uid = str(uuid4())
    cid = str(uuid4())
    email = f"m5_{role}_{uid[:8]}@example.com"
    cur.execute("INSERT INTO organizations (id, name, slug) VALUES (%s, 'M5 Obs Org', %s)", (org_id, f"m5-{org_id[:8]}"))
    cur.execute("INSERT INTO auth.users (id, email, email_verified) VALUES (%s, %s, TRUE)", (uid, email))
    cur.execute("INSERT INTO org_members (org_id, user_id, role) VALUES (%s, %s, %s)", (org_id, uid, role))
    cur.execute(
        "INSERT INTO clients (id, org_id, name, primary_domain, is_demo) VALUES (%s, %s, 'M5 Brand', 'm5brand.example', FALSE)",
        (cid, org_id),
    )
    cur.close()
    conn.close()
    return org_id, uid, email, cid


def _cleanup_org(org_id: str, uid: str) -> None:
    conn = psycopg2.connect(get_admin_dsn())
    conn.autocommit = True
    cur = conn.cursor()
    cur.execute("DELETE FROM audit_log WHERE org_id = %s", (org_id,))
    cur.execute("DELETE FROM org_members WHERE org_id = %s", (org_id,))
    cur.execute("DELETE FROM organizations WHERE id = %s", (org_id,))
    cur.execute("DELETE FROM auth.users WHERE id = %s", (uid,))
    cur.close()
    conn.close()


async def test_per_website_and_global_cost_circuit_breaker(monkeypatch: pytest.MonkeyPatch) -> None:
    org_id, uid, email, cid = _make_org_user_client("owner")
    conn = psycopg2.connect(get_admin_dsn())
    conn.autocommit = True
    cur = conn.cursor()
    pid = str(uuid4())
    cur.execute(
        "INSERT INTO prompts (id, client_id, text, engines, is_active) VALUES (%s, %s, 'Test prompt', ARRAY['chatgpt']::engine_t[], TRUE)",
        (pid, cid),
    )
    cur.execute(
        "UPDATE clients SET settings = '{\"billing_limits\": {\"max_monthly_spend_usd\": 10.0, \"max_runs_per_day\": 500}}'::jsonb WHERE id = %s",
        (cid,),
    )
    cur.execute(
        """
        INSERT INTO agent_runs (client_id, agent, status, cost_usd, started_at, finished_at)
        VALUES (%s, 'draft_generator', 'succeeded', 10.50, now(), now())
        """,
        (cid,),
    )
    cur.close()
    conn.close()

    try:
        with TestClient(app) as client:
            tok = client.post("/api/v1/auth/dev-login", json={"email": email}).json()["access_token"]
            hdrs = {"Authorization": f"Bearer {tok}"}

            # Dry run reports circuit breaker warning
            prev = client.post(
                f"/api/v1/clients/{cid}/collection/run?dry_run=true",
                headers=hdrs,
                json={"mock": False},
            )
            assert prev.status_code == 200
            assert prev.json()["circuit_breaker"]["allowed"] is False

            # Live collection execution blocked with 429 and actionable reason
            blocked = client.post(
                f"/api/v1/clients/{cid}/collection/run",
                headers=hdrs,
                json={"mock": False},
            )
            assert blocked.status_code == 429
            assert "monthly spend cap reached" in blocked.json()["detail"].lower()

            # Now test global monthly cap circuit breaker when website cap is high
            conn2 = psycopg2.connect(get_admin_dsn())
            conn2.autocommit = True
            cur2 = conn2.cursor()
            cur2.execute(
                "UPDATE clients SET settings = '{\"billing_limits\": {\"max_monthly_spend_usd\": 5000.0}}'::jsonb WHERE id = %s",
                (cid,),
            )
            cur2.close()
            conn2.close()

            monkeypatch.setattr(settings, "global_monthly_cost_cap_usd", 5.0)
            blocked_global = client.post(
                f"/api/v1/clients/{cid}/collection/run",
                headers=hdrs,
                json={"mock": False},
            )
            assert blocked_global.status_code == 429
            assert "global monthly platform cost circuit breaker" in blocked_global.json()["detail"].lower()

            client.portal.call(engine.dispose)  # type: ignore[union-attr]

        # Scheduled worker batch also stops when circuit breaker is tripped
        class DummyRedis:
            async def enqueue_job(self, *args: object, **kwargs: object) -> None:
                raise AssertionError("Should not enqueue when circuit breaker is tripped")

        try:
            sched_res = await schedule_collection(
                {"redis": DummyRedis()},
                client_id=cid,
                trigger="cron",
                jitter_seconds=0.0,
                use_mock=False,
            )
            assert sched_res["scheduled"] == 0
            assert len(sched_res["stopped_clients"]) == 1
        finally:
            await engine.dispose()
    finally:
        conn = psycopg2.connect(get_admin_dsn())
        conn.autocommit = True
        with conn.cursor() as cur:
            cur.execute("DELETE FROM collection_batches WHERE client_id = %s", (cid,))
            cur.execute("DELETE FROM agent_runs WHERE client_id = %s", (cid,))
            cur.execute("DELETE FROM prompts WHERE client_id = %s", (cid,))
            cur.execute("DELETE FROM clients WHERE id = %s", (cid,))
        conn.close()
        _cleanup_org(org_id, uid)


def test_admin_metrics_retention_and_client_export_and_full_deletion(tmp_path: Path) -> None:
    org_id, uid, email, cid = _make_org_user_client("owner")
    shot_dir = Path(__file__).resolve().parents[3] / "scratch" / "test_shots_m5"
    shot_dir.mkdir(parents=True, exist_ok=True)
    shot_file = shot_dir / f"{cid}_shot.png"
    shot_file.write_bytes(b"png-bytes-m5")

    storage_key = f"screenshots/{cid}/answer.png"
    report_key = f"reports/{cid}/exec.html"
    storage_service.put_artifact(storage_key, b"img-data", "image/png")
    storage_service.put_artifact(report_key, b"<html>report</html>", "text/html")

    feeds_dir = FEEDS_BUILD_BASE / cid
    feeds_dir.mkdir(parents=True, exist_ok=True)
    (feeds_dir / "index.html").write_text("<html>feed</html>", encoding="utf-8")

    conn = psycopg2.connect(get_admin_dsn())
    conn.autocommit = True
    cur = conn.cursor()
    pid = str(uuid4())
    aid = str(uuid4())
    old_aid = str(uuid4())
    cur.execute(
        "INSERT INTO prompts (id, client_id, text, engines, is_active) VALUES (%s, %s, 'M5 Export Prompt', ARRAY['chatgpt']::engine_t[], TRUE)",
        (pid, cid),
    )
    cur.execute(
        """
        INSERT INTO answers (id, client_id, prompt_id, engine, mode, status, raw_text, screenshot_path, screenshot_storage_key, collected_at)
        VALUES (%s, %s, %s, 'chatgpt', 'api', 'succeeded', 'Raw brand answer text', %s, %s, now())
        """,
        (aid, cid, pid, str(shot_file), storage_key),
    )
    cur.execute(
        """
        INSERT INTO answers (id, client_id, prompt_id, engine, mode, status, error, collected_at)
        VALUES (%s, %s, %s, 'chatgpt', 'api', 'failed', 'Old error', %s)
        """,
        (old_aid, cid, pid, datetime.now(UTC) - timedelta(days=45)),
    )
    cur.execute(
        """
        INSERT INTO integrations (client_id, provider, account_ref, tokens_enc, status, auth_status)
        VALUES (%s, 'ga4', '123456', E'\\\\xdeadbeef', 'error', 'permission_denied')
        """,
        (cid,),
    )
    cur.execute(
        """
        INSERT INTO executive_reports (client_id, title, report_type, storage_url)
        VALUES (%s, 'Q4 Report', 'visibility_audit', %s)
        """,
        (cid, report_key),
    )
    cur.execute(
        "INSERT INTO agent_runs (client_id, agent, status, cost_usd, started_at, finished_at) VALUES (%s, 'brief_generator', 'succeeded', 0.25, now(), now())",
        (cid,),
    )
    cur.close()
    conn.close()

    try:
        with TestClient(app) as client:
            tok = client.post("/api/v1/auth/dev-login", json={"email": email}).json()["access_token"]
            hdrs = {"Authorization": f"Bearer {tok}"}

            # 1. /admin/metrics (JSON + Prometheus)
            m_json = client.get("/api/v1/admin/metrics", headers=hdrs)
            assert m_json.status_code == 200
            m_data = m_json.json()
            assert m_data["job_failures"]["failed_answers_7d"] >= 0
            assert m_data["integration_auth_failures"] >= 1
            assert m_data["alerts"]["integration_auth_failures"]["triggered"] is True
            assert len(m_data["llm_spend_per_website_per_day"]) >= 1

            m_prom = client.get("/api/v1/admin/metrics?format=prometheus", headers=hdrs)
            assert m_prom.status_code == 200
            assert "footnote_integration_auth_failures" in m_prom.text

            # 2. Retention prune removes expired failed answer (>30d) cleanly
            prune_res = client.post(
                "/api/v1/admin/maintenance/prune",
                headers=hdrs,
                json={"client_id": cid, "failed_answers_days": 30},
            )
            assert prune_res.status_code == 200
            assert prune_res.json()["pruned_failed_answers"] == 1

            # 3. Export JSON + CSV (no encrypted secrets leaked!)
            exp_json = client.get(f"/api/v1/clients/{cid}/export?format=json", headers=hdrs)
            assert exp_json.status_code == 200
            ej = exp_json.json()
            assert ej["client"]["id"] == cid
            assert len(ej["data"]["answers"]) == 1
            assert ej["data"]["answers"][0]["raw_text"] == "Raw brand answer text"
            assert "tokens_enc" not in json.dumps(ej)
            assert "deadbeef" not in json.dumps(ej)

            exp_csv = client.get(f"/api/v1/clients/{cid}/export?format=csv", headers=hdrs)
            assert exp_csv.status_code == 200
            assert "text/csv" in exp_csv.headers["content-type"]
            rows = list(csv.reader(io.StringIO(exp_csv.text)))
            assert rows[0] == ["section", "record_id", "timestamp", "data_json"]
            assert any(r[0] == "answers" for r in rows)

            # 4. Delete preview + full deletion removes DB rows, screenshot, storage artifacts, Feeds dir & emits receipt
            del_prev = client.delete(f"/api/v1/clients/{cid}?dry_run=true", headers=hdrs)
            assert del_prev.status_code == 200
            assert del_prev.json()["counts"]["answers"] == 1
            assert del_prev.json()["reversible"] is False

            del_exec = client.delete(f"/api/v1/clients/{cid}", headers=hdrs)
            assert del_exec.status_code == 200
            receipt = del_exec.json()
            assert receipt["status"] == "deleted"
            assert receipt["deleted_counts"]["answers"] == 1
            assert receipt["deleted_counts"]["clients"] == 1
            assert receipt["deleted_artifacts"] >= 3
            assert receipt["receipt_audit_id"]

            assert not shot_file.exists(), "Raw screenshot file must be deleted"
            assert storage_service.get_artifact(storage_key) is None
            assert storage_service.get_artifact(report_key) is None
            assert not feeds_dir.exists(), "Hosted Feeds directory must be removed"

            # Verify client + answers truly gone and audit receipt remains
            v_conn = psycopg2.connect(get_admin_dsn())
            with v_conn.cursor() as v_cur:
                v_cur.execute("SELECT COUNT(*) FROM clients WHERE id = %s", (cid,))
                assert v_cur.fetchone()[0] == 0
                v_cur.execute("SELECT COUNT(*) FROM answers WHERE client_id = %s", (cid,))
                assert v_cur.fetchone()[0] == 0
                v_cur.execute("SELECT action FROM audit_log WHERE id = %s", (receipt["receipt_audit_id"],))
                assert v_cur.fetchone()[0] == "client.deleted"
            v_conn.close()

            client.portal.call(engine.dispose)  # type: ignore[union-attr]
    finally:
        shutil.rmtree(shot_dir, ignore_errors=True)
        shutil.rmtree(feeds_dir, ignore_errors=True)
        _cleanup_org(org_id, uid)
