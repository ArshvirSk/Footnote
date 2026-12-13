"""Milestone 2 tests: unified Fix queue, honest DO/DRAFT/MARK rules, and single-issue verification."""

from __future__ import annotations

from collections.abc import Iterator
from uuid import uuid4

import httpx
import psycopg2
import pytest
from fastapi.testclient import TestClient
from services.api.app.audit import audit_rule_on_target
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


@pytest.mark.asyncio
async def test_single_rule_target_verification_unit() -> None:
    """audit_rule_on_target re-checks ONLY the named rule against a single response."""
    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nAllow: /\nSitemap: https://site.test/sitemap.xml\n")
        return httpx.Response(
            200,
            headers={"content-type": "text/html"},
            text='<html><head><title>Site Test</title></head><body><h1>Hello</h1></body></html>',
        )

    transport = httpx.MockTransport(handler)
    passed_robots, _ = await audit_rule_on_target(
        rule="ai_bot_blocked",
        target_url="https://site.test/robots.txt",
        base_url="https://site.test",
        transport=transport,
    )
    assert passed_robots is True

    passed_desc, detail_desc = await audit_rule_on_target(
        rule="missing_description",
        target_url="https://site.test/",
        base_url="https://site.test",
        transport=transport,
    )
    assert passed_desc is False
    assert "description" in detail_desc.lower()


def test_unified_fix_queue_honest_actions_and_gap_proof(
    client: TestClient,
    seed_test_tenants: None,
) -> None:
    headers = _auth_headers(client, "user_a@test.com")
    res = client.post(
        "/api/v1/clients",
        json={"name": "Fix Honest Co", "primary_domain": "fixhonest.example"},
        headers=headers,
    )
    assert res.status_code == 201
    cid = res.json()["id"]

    conn = psycopg2.connect(get_admin_dsn())
    conn.autocommit = True
    try:
        cur = conn.cursor()
        # Seed 1 prompt, 1 slipped gap, 1 failed run, 1 finished audit + critical finding, 1 pending refresh proposal
        cur.execute(
            "INSERT INTO prompts (client_id, text) VALUES (%s, %s) RETURNING id",
            (cid, "Best compliance monitoring software"),
        )
        pid = str(cur.fetchone()[0])

        cur.execute(
            "INSERT INTO gaps (client_id, prompt_id, gap_type, status, detected_at) "
            "VALUES (%s, %s, 'slipped', 'open', now() - interval '2 days') RETURNING id",
            (cid, pid),
        )
        gid = str(cur.fetchone()[0])

        cur.execute(
            "INSERT INTO answers (client_id, prompt_id, engine, mode, run_index, status, error, run_day, collected_at) "
            "VALUES (%s, %s, 'gemini', 'api', 1, 'failed', 'timeout 504', CURRENT_DATE, now())",
            (cid, pid),
        )

        audit_id = str(uuid4())
        cur.execute(
            "INSERT INTO audits (id, client_id, started_at, finished_at, score, summary) "
            "VALUES (%s, %s, now(), now(), 60, '{}'::jsonb)",
            (audit_id, cid),
        )
        cur.execute(
            """
            INSERT INTO audit_findings (client_id, audit_id, category, severity, url, rule, detail, fix_owner, status)
            VALUES (%s, %s, 'schema', 'critical', 'https://fixhonest.example/', 'missing_json_ld',
                    'No JSON-LD structured data', 'client_dev', 'open')
            RETURNING id
            """,
            (cid, audit_id),
        )
        fid = str(cur.fetchone()[0])

        cur.execute(
            "INSERT INTO content_items (client_id, slug, status) VALUES (%s, 'compliance-guide', 'refresh_needed') RETURNING id",
            (cid,),
        )
        item_id = str(cur.fetchone()[0])
        cur.execute(
            "INSERT INTO refresh_proposals (client_id, content_item_id, diff_summary, status) "
            "VALUES (%s, %s, 'Citation share dropped 15 pct', 'pending') RETURNING id",
            (cid, item_id),
        )
        rp_id = str(cur.fetchone()[0])

        # 1. Unified queue returns all 5 source categories sorted by impact
        q_res = client.get(f"/api/v1/clients/{cid}/fix/issues", headers=headers)
        assert q_res.status_code == 200, q_res.text
        q_data = q_res.json()
        source_types = {item["source_type"] for item in q_data["issues"]}
        assert {"audit_finding", "gap", "failed_run", "stale_content", "integration"}.issubset(source_types)

        audit_item = next(i for i in q_data["issues"] if i["issue_key"] == f"audit_finding:{fid}")
        assert audit_item["remediation_mode"] == "draft"
        assert audit_item["action_label"] == "Generate fix for client developer"
        assert "Fix now" not in (audit_item["action_label"] or "")

        gap_item = next(i for i in q_data["issues"] if i["issue_key"] == f"gap:{gid}")
        assert gap_item["remediation_mode"] == "do"
        assert gap_item["action_label"] == "Create brief for this gap"

        failed_item = next(i for i in q_data["issues"] if i["source_type"] == "failed_run")
        assert failed_item["action_label"] == "Fix now"

        gsc_item = next(i for i in q_data["issues"] if i["issue_key"] == "integration:gsc")
        assert gsc_item["remediation_mode"] == "cannot_fix"
        assert gsc_item["action_label"] is None
        assert gsc_item["cannot_fix_reason"]

        # 2. DRAFT dev brief generation (with dry_run=true + real execution)
        draft_pre = client.post(
            f"/api/v1/clients/{cid}/fix/issues/audit_finding:{fid}/draft?dry_run=true",
            headers=headers,
        )
        assert draft_pre.status_code == 200
        assert draft_pre.json()["kind"] == "DRAFT"

        draft_real = client.post(
            f"/api/v1/clients/{cid}/fix/issues/audit_finding:{fid}/draft",
            headers=headers,
        )
        assert draft_real.status_code == 200
        assert "application/ld+json" in draft_real.json()["snippet_code"]
        assert "Fix Honest Co" in draft_real.json()["dev_brief_md"]

        # Draft does NOT pretend the finding is fixed
        cur.execute("SELECT status FROM audit_findings WHERE id = %s", (fid,))
        assert cur.fetchone()[0] == "open"

        # 3. MARK enforcement: ignore requires reason, finding cannot be manually marked fixed
        bad_ignore = client.post(
            f"/api/v1/clients/{cid}/fix/issues/audit_finding:{fid}/mark",
            json={"status": "ignored", "reason": ""},
            headers=headers,
        )
        assert bad_ignore.status_code == 422

        bad_fixed = client.post(
            f"/api/v1/clients/{cid}/fix/issues/audit_finding:{fid}/mark",
            json={"status": "fixed"},
            headers=headers,
        )
        assert bad_fixed.status_code == 422

        ok_ignore = client.post(
            f"/api/v1/clients/{cid}/fix/issues/audit_finding:{fid}/mark",
            json={"status": "ignored", "reason": "Waiting on Q3 redesign"},
            headers=headers,
        )
        assert ok_ignore.status_code == 200
        assert ok_ignore.json()["after_status"] == "ignored"

        # 4. Gap "Create brief for this gap" -> creates brief + moves gap to in_progress
        list_q = client.get(f"/api/v1/clients/{cid}/fix/issues", headers=headers)
        assert list_q.status_code == 200
        gap_issue = next(i for i in list_q.json()["issues"] if i["issue_key"] == f"gap:{gid}")
        assert gap_issue["action_label"] == "Create brief for this gap"

        apply_pre = client.post(
            f"/api/v1/clients/{cid}/fix/issues/gap:{gid}/apply?dry_run=true",
            headers=headers,
        )
        assert apply_pre.status_code == 200
        assert apply_pre.json()["counts"]["briefs_created"] == 1

        apply_real = client.post(
            f"/api/v1/clients/{cid}/fix/issues/gap:{gid}/apply",
            headers=headers,
        )
        assert apply_real.status_code == 200
        assert apply_real.json()["after"]["status"] == "in_progress"
        created_item_id = apply_real.json()["after"]["content_item_id"]

        # Gap cannot be marked won without manual_override + reason
        bad_won = client.post(
            f"/api/v1/clients/{cid}/fix/issues/gap:{gid}/mark",
            json={"status": "won", "manual_override": False},
            headers=headers,
        )
        assert bad_won.status_code == 422

        # 5. PRD 1.7 Gap Auto-Win Proof Rules:
        # 5a. Even with answers present, gap cannot auto-win while linked item is NOT published
        v_not_pub = client.post(f"/api/v1/clients/{cid}/fix/issues/gap:{gid}/verify", headers=headers)
        assert v_not_pub.status_code == 200
        assert v_not_pub.json()["verification_result"] == "still_present"
        assert "published" in v_not_pub.json()["verification_detail"].lower()

        # Mark linked content item published 4 days ago (test setup for post-publish day windows)
        cur.execute(
            "UPDATE content_items SET status = 'published', published_at = now() - interval '4 days' WHERE id = %s",
            (created_item_id,),
        )

        # 5b. Simulated (-mock) runs NEVER close a gap!
        for day_offset, run_idx in [(3, 1), (2, 1)]:
            cur.execute(
                "INSERT INTO answers (client_id, prompt_id, engine, mode, run_index, status, raw_text, model_label, raw_json, run_day, collected_at) "
                "VALUES (%s, %s, 'chatgpt', 'api', %s, 'succeeded', 'Fix Honest Co mock', 'chatgpt-mock', '{\"mock\": true}'::jsonb, CURRENT_DATE - %s, now() - (%s || ' days')::interval) "
                "RETURNING id",
                (cid, pid, run_idx, day_offset, str(day_offset)),
            )
            mock_ans_id = str(cur.fetchone()[0])
            cur.execute(
                "INSERT INTO brand_mentions (answer_id, client_id, entity_kind, excerpt) VALUES (%s, %s, 'brand', 'Fix Honest Co mock')",
                (mock_ans_id, cid),
            )

        v_sim = client.post(f"/api/v1/clients/{cid}/fix/issues/gap:{gid}/verify", headers=headers)
        assert v_sim.status_code == 200
        assert v_sim.json()["verification_result"] == "still_present"
        assert v_sim.json()["after_status"] != "won"
        assert "simulated" in v_sim.json()["verification_detail"].lower()

        # 5c. Real runs on only 1 distinct day after publish -> still_present (requires >= 2 distinct days)
        cur.execute(
            "INSERT INTO answers (client_id, prompt_id, engine, mode, run_index, status, raw_text, model_label, run_day, collected_at) "
            "VALUES (%s, %s, 'gemini', 'api', 1, 'succeeded', 'Fix Honest Co day 1', 'gemini-2.5', CURRENT_DATE - 3, now() - interval '3 days') "
            "RETURNING id",
            (cid, pid),
        )
        ans_d1 = str(cur.fetchone()[0])
        cur.execute(
            "INSERT INTO brand_mentions (answer_id, client_id, entity_kind, excerpt) VALUES (%s, %s, 'brand', 'Fix Honest Co day 1')",
            (ans_d1, cid),
        )
        v_one_day = client.post(f"/api/v1/clients/{cid}/fix/issues/gap:{gid}/verify", headers=headers)
        assert v_one_day.status_code == 200
        assert v_one_day.json()["verification_result"] == "still_present"

        # 5d. Add 2 real NON-mention runs on a 2nd day so rate is 1/3 (33% < 50%) -> still_present
        for idx in (1, 2):
            cur.execute(
                "INSERT INTO answers (client_id, prompt_id, engine, mode, run_index, status, raw_text, model_label, run_day, collected_at) "
                "VALUES (%s, %s, 'gemini', 'api', %s, 'succeeded', 'Unrelated answer', 'gemini-2.5', CURRENT_DATE - 1, now() - interval '1 day')",
                (cid, pid, idx),
            )
        v_low_rate = client.post(f"/api/v1/clients/{cid}/fix/issues/gap:{gid}/verify", headers=headers)
        assert v_low_rate.status_code == 200
        assert v_low_rate.json()["verification_result"] == "still_present"

        # 5e. Add real mention+citation runs so >= 50% across >= 2 distinct days -> automatic won!
        for idx in (3, 4):
            cur.execute(
                "INSERT INTO answers (client_id, prompt_id, engine, mode, run_index, status, raw_text, model_label, run_day, collected_at) "
                "VALUES (%s, %s, 'gemini', 'api', %s, 'succeeded', 'Fix Honest Co wins compliance tracking.', 'gemini-2.5', CURRENT_DATE - 1, now() - interval '1 day') "
                "RETURNING id",
                (cid, pid, idx),
            )
            ans_win = str(cur.fetchone()[0])
            cur.execute(
                "INSERT INTO brand_mentions (answer_id, client_id, entity_kind, excerpt) VALUES (%s, %s, 'brand', 'Fix Honest Co wins compliance tracking.')",
                (ans_win, cid),
            )

        v_after = client.post(
            f"/api/v1/clients/{cid}/fix/issues/gap:{gid}/verify",
            headers=headers,
        )
        assert v_after.status_code == 200
        v_data = v_after.json()
        assert v_data["verification_result"] == "verified_fixed"
        assert v_data["after_status"] == "won"
        assert len(v_data["proof_runs"]) >= 2

        # Confirm automatic won did not set manual_override
        cur.execute("SELECT status, manual_override FROM gaps WHERE id = %s", (gid,))
        g_row = cur.fetchone()
        assert g_row[0] == "won"
        assert g_row[1] is False

        # Manual override won with reason works on another gap
        cur.execute(
            "INSERT INTO gaps (client_id, prompt_id, gap_type, status) VALUES (%s, %s, 'absent', 'open') RETURNING id",
            (cid, pid),
        )
        gid2 = str(cur.fetchone()[0])
        manual_won = client.post(
            f"/api/v1/clients/{cid}/fix/issues/gap:{gid2}/mark",
            json={"status": "won", "manual_override": True, "reason": "Confirmed manually in stakeholder call"},
            headers=headers,
        )
        assert manual_won.status_code == 200
        assert manual_won.json()["manual_override"] is True

        # Sanity check stale content proposal is tracked
        assert any(i["issue_key"] == f"stale_content:{rp_id}" for i in q_data["issues"])
    finally:
        conn.close()


def test_simulated_collection_blocked_on_non_demo_clients(
    client: TestClient,
    seed_test_tenants: None,
) -> None:
    """Simulated (-mock) runs are strictly blocked on real (is_demo=false) websites across API, worker, and adapter."""
    from services.api.app.schemas import EngineType
    from services.workers.app.adapters import EngineNotConfiguredError, get_adapter
    from services.workers.app.worker import collect_and_parse, schedule_collection

    headers = _auth_headers(client, "user_a@test.com")
    res = client.post(
        "/api/v1/clients",
        json={"name": "Real Guard Site", "primary_domain": "realguard.example"},
        headers=headers,
    )
    assert res.status_code == 201
    cid = res.json()["id"]
    assert res.json()["is_demo"] is False

    # 1. API rejects mock=True on non-demo client
    api_mock = client.post(
        f"/api/v1/clients/{cid}/collection/run",
        json={"mock": True},
        headers=headers,
    )
    assert api_mock.status_code == 400
    assert "demo websites" in api_mock.json()["detail"].lower()

    # 2. Onboarding auto-calibrate rejects run_mock_baseline=True on non-demo client
    onboard_mock = client.post(
        f"/api/v1/clients/{cid}/onboarding/auto-calibrate",
        json={"run_mock_baseline": True, "run_audit": False, "target_prompts": 5},
        headers=headers,
    )
    assert onboard_mock.status_code == 400

    # 3. Adapter factory rejects mock fallback when allow_mock_fallback=False
    with pytest.raises(EngineNotConfiguredError):
        get_adapter(EngineType.CHATGPT, force_mock=True, allow_mock_fallback=False)

    # 4. Worker scheduler & collector refuse simulated runs for non-demo client
    conn = psycopg2.connect(get_admin_dsn())
    conn.autocommit = True
    try:
        cur = conn.cursor()
        cur.execute("INSERT INTO prompts (client_id, text) VALUES (%s, %s) RETURNING id", (cid, "Guard test prompt"))
        pid = str(cur.fetchone()[0])

        from datetime import UTC, datetime
        from functools import partial

        assert client.portal is not None
        with pytest.raises(ValueError, match="demo clients"):
            client.portal.call(partial(schedule_collection, {"redis": None}, cid, prompt_id=pid, use_mock=True))

        # Direct queued row + collect_and_parse(use_mock=True) fails closed without creating mock text
        cur.execute(
            "INSERT INTO answers (client_id, prompt_id, engine, mode, run_index, geo, status, run_day) "
            "VALUES (%s, %s, 'chatgpt', 'api', 1, 'IN', 'queued', CURRENT_DATE) RETURNING id",
            (cid, pid),
        )
        aid = str(cur.fetchone()[0])
        today_iso = datetime.now(UTC).date().isoformat()
        client.portal.call(
            partial(
                collect_and_parse,
                {"redis": None},
                str(uuid4()),
                cid,
                pid,
                "chatgpt",
                1,
                "Guard test prompt",
                "IN",
                today_iso,
                use_mock=True,
            )
        )
        cur.execute("SELECT status, model_label, error FROM answers WHERE id = %s", (aid,))
        row = cur.fetchone()
        assert row[0] == "failed"
        assert row[1] is None
        assert "demo websites" in (row[2] or "").lower()
    finally:
        cur = conn.cursor()
        cur.execute("DELETE FROM clients WHERE id = %s", (cid,))
        conn.close()
