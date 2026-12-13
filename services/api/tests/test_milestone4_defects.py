"""Milestone 4 backend regression tests for known audit defects:
1. Persisted claim verification / waiver with reason + approval gate enforcement + content dry_run previews.
2. Real billing_limits persistence, listing, preview, and before/after receipt payload.
3. Search analytics sync receipt window, row counts, and synthetic demo flag.
"""

from __future__ import annotations

from collections.abc import Iterator
from uuid import uuid4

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
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def _cleanup_client(cid: str) -> None:
    with psycopg2.connect(get_admin_dsn()) as conn:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM clients WHERE id = %s::uuid", (cid,))
        conn.commit()


def test_m4_claim_verification_persists_and_gates_approval(client: TestClient) -> None:
    headers = _auth_headers(client, "user_a@test.com")
    create_client = client.post(
        "/api/v1/clients",
        headers=headers,
        json={"name": f"M4 Claims Site {uuid4().hex[:6]}", "primary_domain": "m4-claims.example"},
    )
    assert create_client.status_code == 201, create_client.text
    cid = create_client.json()["id"]

    try:
        item_res = client.post(
            f"/api/v1/clients/{cid}/content/items",
            headers=headers,
            json={"type": "article", "title": "Grounded Enterprise Guide", "slug": "grounded-guide"},
        )
        assert item_res.status_code == 201, item_res.text
        item_id = item_res.json()["id"]

        # Dry-run preview for manual version creation
        preview_ver = client.post(
            f"/api/v1/clients/{cid}/content/items/{item_id}/versions?dry_run=true",
            headers=headers,
            json={
                "title": "Grounded Enterprise Guide v1",
                "body_md": "# Overview\n\nCut onboarding time by 42%.",
                "claims": [
                    {"claim": "Cut onboarding time by 42%", "source": "Q3 Benchmark", "status": "unverified"},
                    {"claim": "SOC2 Type II certified", "source": "Trust Center", "status": "unverified"},
                ],
            },
        )
        assert preview_ver.status_code == 200, preview_ver.text
        assert preview_ver.json()["dry_run"] is True
        assert preview_ver.json()["counts"]["claims_count"] == 2

        ver_res = client.post(
            f"/api/v1/clients/{cid}/content/items/{item_id}/versions",
            headers=headers,
            json={
                "title": "Grounded Enterprise Guide v1",
                "body_md": "# Overview\n\nCut onboarding time by 42%.",
                "claims": [
                    {"claim": "Cut onboarding time by 42%", "source": "Q3 Benchmark", "status": "unverified"},
                    {"claim": "SOC2 Type II certified", "source": "Trust Center", "status": "unverified"},
                ],
            },
        )
        assert ver_res.status_code == 201, ver_res.text
        version_id = ver_res.json()["id"]

        approvals_res = client.get(f"/api/v1/clients/{cid}/content/approvals", headers=headers)
        assert approvals_res.status_code == 200
        approval = next(a for a in approvals_res.json() if a["subject_id"] == version_id)
        approval_id = approval["id"]

        # Preview approve should warn about unverified claims
        appr_preview = client.post(
            f"/api/v1/clients/{cid}/content/approvals/{approval_id}/action?dry_run=true",
            headers=headers,
            json={"action": "approve"},
        )
        assert appr_preview.status_code == 200, appr_preview.text
        assert appr_preview.json()["counts"]["unverified_claims"] == 2
        assert len(appr_preview.json()["warnings"]) >= 1

        # Real approval must be blocked (409) until claims are verified or waived
        blocked = client.post(
            f"/api/v1/clients/{cid}/content/approvals/{approval_id}/action",
            headers=headers,
            json={"action": "approve", "comment": "Skipping verification"},
        )
        assert blocked.status_code == 409, blocked.text

        # Too-short note rejected
        short_note = client.post(
            f"/api/v1/clients/{cid}/content/items/{item_id}/versions/{version_id}/claims/0/verify",
            headers=headers,
            json={"decision": "verify", "note": "ok"},
        )
        assert short_note.status_code in (400, 422)

        # Verify claim 0
        v0 = client.post(
            f"/api/v1/clients/{cid}/content/items/{item_id}/versions/{version_id}/claims/0/verify",
            headers=headers,
            json={"decision": "verify", "note": "Checked Q3 benchmark spreadsheet row 14."},
        )
        assert v0.status_code == 200, v0.text
        v0_data = v0.json()
        assert v0_data["new_status"] == "verified"
        assert v0_data["verified_by"] == "user_a@test.com"
        assert v0_data["unverified_remaining"] == 1

        # Waive claim 1 with recorded reason
        v1 = client.post(
            f"/api/v1/clients/{cid}/content/items/{item_id}/versions/{version_id}/claims/1/verify",
            headers=headers,
            json={"decision": "waive", "note": "Security attestation linked on Trust page; waived here."},
        )
        assert v1.status_code == 200, v1.text
        v1_data = v1.json()
        assert v1_data["new_status"] == "waived"
        assert v1_data["unverified_remaining"] == 0

        # Confirm persistence on reload
        reloaded = client.get(f"/api/v1/clients/{cid}/content/items/{item_id}", headers=headers)
        assert reloaded.status_code == 200
        claims = reloaded.json()["current_version"]["claims"]
        assert claims[0]["status"] == "verified"
        assert claims[0]["verified_by"] == "user_a@test.com"
        assert claims[0]["verification_note"] == "Checked Q3 benchmark spreadsheet row 14."
        assert claims[1]["status"] == "waived"
        assert claims[1]["verification_note"] == "Security attestation linked on Trust page; waived here."

        # Now approval succeeds
        approved = client.post(
            f"/api/v1/clients/{cid}/content/approvals/{approval_id}/action",
            headers=headers,
            json={"action": "approve", "comment": "All claims cleared."},
        )
        assert approved.status_code == 200, approved.text
        assert approved.json()["new_status"] == "approved"

        # Publish dry_run preview works once approved
        pub_preview = client.patch(
            f"/api/v1/clients/{cid}/content/items/{item_id}?dry_run=true",
            headers=headers,
            json={"status": "published"},
        )
        assert pub_preview.status_code == 200, pub_preview.text
        assert pub_preview.json()["dry_run"] is True
        assert pub_preview.json()["warnings"] == []

        # Full publish loop with a configured feeds target: dry_run preview -> real publish
        target_res = client.post(
            f"/api/v1/clients/{cid}/publish-targets",
            headers=headers,
            json={
                "name": "Footnote Edge Feeds",
                "kind": "feeds",
                "is_default": True,
                "config": {"subdomain": "feeds.m4-claims.example"},
            },
        )
        assert target_res.status_code == 201, target_res.text
        target_id = target_res.json()["id"]

        item_pub_preview = client.post(
            f"/api/v1/clients/{cid}/content-items/{item_id}/publish?dry_run=true",
            headers=headers,
            json={"target_id": target_id, "post_status": "publish"},
        )
        assert item_pub_preview.status_code == 200, item_pub_preview.text
        assert item_pub_preview.json()["dry_run"] is True
        assert item_pub_preview.json()["publishes_externally"] is True

        item_pub = client.post(
            f"/api/v1/clients/{cid}/content-items/{item_id}/publish",
            headers=headers,
            json={"target_id": target_id, "post_status": "publish"},
        )
        assert item_pub.status_code == 200, item_pub.text
        assert item_pub.json()["target_id"] == target_id
        assert item_pub.json()["publication_id"]
    finally:
        _cleanup_client(cid)


def test_m4_billing_limits_real_persistence_and_preview(client: TestClient) -> None:
    headers = _auth_headers(client, "user_a@test.com")
    create_client = client.post(
        "/api/v1/clients",
        headers=headers,
        json={"name": f"M4 Caps Site {uuid4().hex[:6]}", "primary_domain": "m4-caps.example"},
    )
    assert create_client.status_code == 201, create_client.text
    cid = create_client.json()["id"]

    try:
        # Initially unconfigured -> explicit default cap structure
        initial = client.get(f"/api/v1/admin/clients/{cid}/billing-limits", headers=headers)
        assert initial.status_code == 200, initial.text
        assert initial.json()["configured"] is False
        assert initial.json()["billing_limits"]["max_monthly_spend_usd"] == 500.0

        # Dry run preview shows before -> after
        preview = client.patch(
            f"/api/v1/admin/clients/{cid}/billing-limits?dry_run=true",
            headers=headers,
            json={"max_prompts": 2500, "max_monthly_spend_usd": 925.5, "max_runs_per_day": 120},
        )
        assert preview.status_code == 200, preview.text
        assert preview.json()["dry_run"] is True
        assert preview.json()["counts"]["max_prompts"] == 2500

        # Save real caps
        saved = client.patch(
            f"/api/v1/admin/clients/{cid}/billing-limits",
            headers=headers,
            json={"max_prompts": 2500, "max_monthly_spend_usd": 925.5, "max_runs_per_day": 120},
        )
        assert saved.status_code == 200, saved.text
        body = saved.json()
        assert body["before_limits"]["max_prompts"] == 1000
        assert body["billing_limits"] == {
            "max_prompts": 2500,
            "max_monthly_spend_usd": 925.5,
            "max_runs_per_day": 120,
        }

        # List endpoint returns persisted saved values
        listed = client.get("/api/v1/admin/billing-limits", headers=headers)
        assert listed.status_code == 200, listed.text
        entry = next(x for x in listed.json() if x["client_id"] == cid)
        assert entry["configured"] is True
        assert entry["billing_limits"]["max_monthly_spend_usd"] == 925.5
        assert entry["billing_limits"]["max_prompts"] == 2500
        assert entry["billing_limits"]["max_runs_per_day"] == 120
    finally:
        _cleanup_client(cid)


def test_m4_search_sync_returns_window_rows_and_synthetic_flag(client: TestClient) -> None:
    headers = _auth_headers(client, "user_a@test.com")
    create_client = client.post(
        "/api/v1/clients",
        headers=headers,
        json={"name": f"M4 Search Site {uuid4().hex[:6]}", "primary_domain": "m4-search.example"},
    )
    assert create_client.status_code == 201, create_client.text
    cid = create_client.json()["id"]

    try:
        # Real (is_demo=false) website refuses unconnected sync instead of seeding fake data
        blocked = client.post(
            f"/api/v1/clients/{cid}/analytics/search/sync-now?days=7",
            headers=headers,
            json={},
        )
        assert blocked.status_code == 400

        # Promote to demo client to verify demo sync window rows & synthetic flag
        conn = psycopg2.connect(get_admin_dsn())
        conn.autocommit = True
        conn.cursor().execute("UPDATE clients SET is_demo = TRUE WHERE id = %s", (cid,))
        conn.close()

        res = client.post(
            f"/api/v1/clients/{cid}/analytics/search/sync-now?days=7",
            headers=headers,
            json={},
        )
        assert res.status_code == 200, res.text
        data = res.json()
        assert data["synced_days"] == 7
        assert data["date_from"]
        assert data["date_to"]
        assert data["gsc_rows_synced"] >= 7
        assert data["ga4_rows_synced"] == 7 * 6
        assert data["total_rows_synced"] == data["gsc_rows_synced"] + data["ga4_rows_synced"]
        assert data["is_synthetic"] is True
        assert data["data_source"] == "demo_seed"
    finally:
        _cleanup_client(cid)
