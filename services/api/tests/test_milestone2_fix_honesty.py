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
        assert gap_item["action_label"] == "Fix now"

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

        # 4. Gap DO Fix now -> creates brief + moves gap to in_progress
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

        # Gap cannot be marked won without manual_override + reason
        bad_won = client.post(
            f"/api/v1/clients/{cid}/fix/issues/gap:{gid}/mark",
            json={"status": "won", "manual_override": False},
            headers=headers,
        )
        assert bad_won.status_code == 422

        # 5. Gap Verify before proof -> still_present; after proving answer -> automatic won with proof_runs!
        v_before = client.post(
            f"/api/v1/clients/{cid}/fix/issues/gap:{gid}/verify",
            headers=headers,
        )
        assert v_before.status_code == 200
        assert v_before.json()["verification_result"] == "still_present"

        cur.execute(
            "INSERT INTO answers (client_id, prompt_id, engine, mode, run_index, status, raw_text, run_day, collected_at) "
            "VALUES (%s, %s, 'chatgpt', 'api', 1, 'succeeded', 'Fix Honest Co leads compliance tracking.', CURRENT_DATE, now()) "
            "RETURNING id",
            (cid, pid),
        )
        ans_id = str(cur.fetchone()[0])
        cur.execute(
            "INSERT INTO brand_mentions (answer_id, client_id, entity_kind, excerpt) "
            "VALUES (%s, %s, 'brand', 'Fix Honest Co leads compliance tracking.')",
            (ans_id, cid),
        )

        v_after = client.post(
            f"/api/v1/clients/{cid}/fix/issues/gap:{gid}/verify",
            headers=headers,
        )
        assert v_after.status_code == 200
        v_data = v_after.json()
        assert v_data["verification_result"] == "verified_fixed"
        assert v_data["after_status"] == "won"
        assert len(v_data["proof_runs"]) >= 1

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
