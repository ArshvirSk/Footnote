"""Exhaustive OpenAPI-driven Multi-Tenant & RBAC Isolation Test Suite (Milestone 3).

1. Dynamically inspects FastAPI's OpenAPI schema and FAILS if any route is added
   without being covered here or explicitly justified in PUBLIC_ALLOWLIST.
2. Seeds two organizations (Org A, Org B), two clients per org (A1, A2, B1, B2),
   users of every role (owner, admin, strategist, editor, client_approver, client_viewer),
   and real nested IDs for every resource type in both tenants.
3. Verifies cross-org, cross-client (A1 vs A2), nested-ID IDOR, client_viewer
   mutation blocking, and client_approver scope restrictions across all 196 endpoints.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any
from uuid import UUID, uuid4

import psycopg2
import pytest
from fastapi.testclient import TestClient
from services.api.app.db import engine
from services.api.app.main import app
from services.api.tests.conftest import get_admin_dsn

# ─────────────────────────────────────────────────────────────────────────────
# Explicit Public / Non-User-JWT Route Allowlist (audited & tested)
# ─────────────────────────────────────────────────────────────────────────────

PUBLIC_ALLOWLIST: dict[tuple[str, str], str] = {
    ("GET", "/health"): "Public liveness probe",
    ("GET", "/ready"): "Public readiness probe (DB + Redis)",
    ("GET", "/api/v1/auth/config"): "Public login UI feature flags",
    ("POST", "/api/v1/auth/signup"): "Public self-registration",
    ("POST", "/api/v1/auth/login"): "Public email/password authentication",
    ("POST", "/api/v1/auth/verify-email"): "Single-use email verification token exchange",
    ("POST", "/api/v1/auth/resend-verification"): "Rate-limited verification resend",
    ("POST", "/api/v1/auth/forgot-password"): "Rate-limited password reset request",
    ("POST", "/api/v1/auth/reset-password"): "Single-use password reset token exchange",
    ("POST", "/api/v1/auth/refresh"): "Cookie + CSRF refresh rotation",
    ("POST", "/api/v1/auth/logout"): "Cookie + CSRF session revocation",
    ("POST", "/api/v1/auth/dev-login"): "Dev-only login (returns 404 when ENVIRONMENT=production)",
    ("GET", "/api/v1/auth/invitations/preview"): "Signed invite preview (token-scoped)",
    ("POST", "/api/v1/auth/invitations/accept"): "Signed single-use invite acceptance",
    ("POST", "/api/v1/webhooks/stripe"): "Stripe HMAC-SHA256 webhook",
    ("GET", "/feeds/{client_id}/{filename}"): "Public static feed (DB-verified published content only)",
    ("GET", "/api/v1/clients/{client_id}/edge/search"): "Service-to-service X-Internal-Service search (published only)",
    ("POST", "/api/v1/clients/{client_id}/edge/bot-hit"): "Service-to-service X-Internal-Service crawler telemetry",
    ("PUT", "/api/v1/storage/artifacts/{artifact_key}"): "HMAC presigned URL upload (sig-verified)",
}


def _client_spec(
    category: str,
    payload: dict[str, Any] | None = None,
    params: dict[str, str] | None = None,
) -> dict[str, Any]:
    return {"scope": "client", "category": category, "payload": payload, "params": params}


# ─────────────────────────────────────────────────────────────────────────────
# Complete Manifest of Protected Routes (must match FastAPI OpenAPI 1:1)
# ─────────────────────────────────────────────────────────────────────────────

ROUTE_SPECS: dict[tuple[str, str], dict[str, Any]] = {
    # Auth / Invitations (authenticated)
    ("GET", "/api/v1/auth/me"): {"scope": "auth", "category": "read"},
    ("POST", "/api/v1/auth/logout-all"): {"scope": "auth", "category": "read"},
    ("GET", "/api/v1/auth/invitations"): {"scope": "auth_ops", "category": "read"},
    ("POST", "/api/v1/auth/invitations"): {"scope": "auth_invite", "category": "write"},
    ("POST", "/api/v1/auth/invitations/{invite_id}/revoke"): {"scope": "invite_id", "category": "write"},
    # Organizations / Clients root
    ("GET", "/api/v1/clients"): {"scope": "clients_list", "category": "read"},
    ("POST", "/api/v1/clients"): {"scope": "clients_create", "category": "ops_write"},
    ("GET", "/api/v1/clients/{client_id}"): _client_spec("ops_read"),
    ("PATCH", "/api/v1/clients/{client_id}"): _client_spec("ops_write", {"country": "CA"}),
    ("DELETE", "/api/v1/clients/{client_id}"): _client_spec("ops_write", params={"dry_run": "true"}),
    ("GET", "/api/v1/clients/{client_id}/export"): _client_spec("ops_read"),
    # Activity / Setup / Dashboard / Metrics / Tracking / Citations
    ("GET", "/api/v1/clients/{client_id}/activity"): _client_spec("ops_read"),
    ("GET", "/api/v1/clients/{client_id}/setup"): _client_spec("ops_read"),
    ("GET", "/api/v1/clients/{client_id}/dashboard"): _client_spec("client_read"),
    ("GET", "/api/v1/clients/{client_id}/metrics/daily"): _client_spec("ops_read"),
    ("GET", "/api/v1/clients/{client_id}/citations/domains"): _client_spec("ops_read"),
    # Analytics & Search Analytics
    ("GET", "/api/v1/clients/{client_id}/analytics/overview"): _client_spec("ops_read"),
    ("GET", "/api/v1/clients/{client_id}/analytics/timeseries"): _client_spec("ops_read"),
    ("GET", "/api/v1/clients/{client_id}/analytics/engine-share"): _client_spec("ops_read"),
    ("GET", "/api/v1/clients/{client_id}/analytics/won-gaps"): _client_spec("ops_read"),
    ("GET", "/api/v1/clients/{client_id}/analytics/search/summary"): _client_spec("ops_read"),
    ("GET", "/api/v1/clients/{client_id}/analytics/search/timeseries"): _client_spec("ops_read"),
    ("GET", "/api/v1/clients/{client_id}/analytics/search/ai-referrals"): _client_spec("ops_read"),
    ("GET", "/api/v1/clients/{client_id}/analytics/search/queries"): _client_spec("ops_read"),
    ("POST", "/api/v1/clients/{client_id}/analytics/search/sync-now"): _client_spec("ops_write", {}),
    ("GET", "/api/v1/clients/{client_id}/analytics/search/ai-referral-rules"): _client_spec("ops_read"),
    ("PUT", "/api/v1/clients/{client_id}/analytics/search/ai-referral-rules"): _client_spec(
        "ops_write", {"engine": "perplexity", "pattern": "perplexity\\.ai"}
    ),
    ("DELETE", "/api/v1/clients/{client_id}/analytics/search/ai-referral-rules/{rule_id}"): _client_spec("ops_write"),
    # Audits
    ("GET", "/api/v1/clients/{client_id}/audits"): _client_spec("ops_read"),
    ("POST", "/api/v1/clients/{client_id}/audits"): _client_spec("ops_write", {"url": "http://10.0.0.1/"}),
    ("GET", "/api/v1/clients/{client_id}/audits/{audit_id}"): _client_spec("ops_read"),
    ("GET", "/api/v1/clients/{client_id}/audits/{audit_id}/brief"): _client_spec("ops_read"),
    ("PATCH", "/api/v1/clients/{client_id}/audits/{audit_id}/findings/{finding_id}"): _client_spec(
        "ops_write", {"status": "ignored", "reason": "isolation test"}
    ),
    ("POST", "/api/v1/clients/{client_id}/audits/{audit_id}/rerun"): _client_spec("ops_write", {}),
    # Brand Profile, Aliases, Memory
    ("GET", "/api/v1/clients/{client_id}/brand-profile"): _client_spec("ops_read"),
    ("PUT", "/api/v1/clients/{client_id}/brand-profile"): _client_spec("ops_write", {"voice": "Updated"}),
    ("GET", "/api/v1/clients/{client_id}/brand-aliases"): _client_spec("ops_read"),
    ("POST", "/api/v1/clients/{client_id}/brand-aliases"): _client_spec("ops_write", {"alias": "IsoAlias"}),
    ("DELETE", "/api/v1/clients/{client_id}/brand-aliases/{alias_id}"): _client_spec("ops_write"),
    ("GET", "/api/v1/clients/{client_id}/brand-memory"): _client_spec("ops_read"),
    ("POST", "/api/v1/clients/{client_id}/brand-memory/ingest"): _client_spec(
        "ops_write", {"kind": "text", "text": "x" * 60, "title": "Iso"}
    ),
    ("DELETE", "/api/v1/clients/{client_id}/brand-memory/{chunk_id}"): _client_spec("ops_write"),
    # Collection
    ("GET", "/api/v1/clients/{client_id}/collection/health"): _client_spec("ops_read"),
    ("POST", "/api/v1/clients/{client_id}/collection/run"): _client_spec("ops_write", {}),
    ("POST", "/api/v1/clients/{client_id}/collection/engine-check"): _client_spec("ops_write", {}),
    # Competitors & Personas
    ("GET", "/api/v1/clients/{client_id}/competitors"): _client_spec("ops_read"),
    ("POST", "/api/v1/clients/{client_id}/competitors"): _client_spec(
        "ops_write", {"name": "CompIso", "domain": "compiso.example"}
    ),
    ("PATCH", "/api/v1/clients/{client_id}/competitors/{competitor_id}"): _client_spec("ops_write", {"name": "CompIso2"}),
    ("DELETE", "/api/v1/clients/{client_id}/competitors/{competitor_id}"): _client_spec("ops_write"),
    ("GET", "/api/v1/clients/{client_id}/competitors/candidates"): _client_spec("ops_read"),
    ("POST", "/api/v1/clients/{client_id}/competitors/candidates/{candidate_id}/approve"): _client_spec("ops_write", {}),
    ("POST", "/api/v1/clients/{client_id}/competitors/candidates/{candidate_id}/reject"): _client_spec("ops_write", {}),
    ("POST", "/api/v1/clients/{client_id}/competitors/discover"): _client_spec("ops_write", {}),
    ("GET", "/api/v1/clients/{client_id}/competitors/intelligence"): _client_spec("ops_read"),
    ("GET", "/api/v1/clients/{client_id}/competitors/matrix"): _client_spec("ops_read"),
    ("GET", "/api/v1/clients/{client_id}/personas"): _client_spec("ops_read"),
    ("POST", "/api/v1/clients/{client_id}/personas"): _client_spec("ops_write", {"name": "Buyer", "description": "Desc"}),
    ("PATCH", "/api/v1/clients/{client_id}/personas/{persona_id}"): _client_spec("ops_write", {"name": "Buyer2"}),
    ("DELETE", "/api/v1/clients/{client_id}/personas/{persona_id}"): _client_spec("ops_write"),
    # Content, Briefs, Versions, Claims, Approvals, Publishing
    ("GET", "/api/v1/clients/{client_id}/content/pipeline"): _client_spec("ops_read"),
    ("GET", "/api/v1/clients/{client_id}/content/briefs"): _client_spec("ops_read"),
    ("POST", "/api/v1/clients/{client_id}/content/briefs"): _client_spec("ops_write", {"title": "BriefIso"}),
    ("POST", "/api/v1/clients/{client_id}/content/briefs/generate"): _client_spec(
        "ops_write", {"gap_id": "00000000-0000-0000-0000-000000000000"}
    ),
    ("GET", "/api/v1/clients/{client_id}/content/briefs/{brief_id}"): _client_spec("ops_read"),
    ("PATCH", "/api/v1/clients/{client_id}/content/briefs/{brief_id}"): _client_spec("ops_write", {"title": "UpdatedBrief"}),
    ("POST", "/api/v1/clients/{client_id}/content/drafts/generate"): _client_spec(
        "ops_write", {"brief_id": "00000000-0000-0000-0000-000000000000"}
    ),
    ("GET", "/api/v1/clients/{client_id}/content/items"): _client_spec("ops_read"),
    ("POST", "/api/v1/clients/{client_id}/content/items"): _client_spec("ops_write", {"type": "article"}),
    ("GET", "/api/v1/clients/{client_id}/content/items/{item_id}"): _client_spec("ops_read"),
    ("PATCH", "/api/v1/clients/{client_id}/content/items/{item_id}"): _client_spec("ops_write", {"status": "in_review"}),
    ("GET", "/api/v1/clients/{client_id}/content/items/{item_id}/diff"): _client_spec(
        "ops_read", params={"v1": "1", "v2": "1"}
    ),
    ("GET", "/api/v1/clients/{client_id}/content/items/{item_id}/versions"): _client_spec("ops_read"),
    ("POST", "/api/v1/clients/{client_id}/content/items/{item_id}/versions"): _client_spec(
        "ops_write", {"title": "V", "body_md": "Body"}
    ),
    ("GET", "/api/v1/clients/{client_id}/content/items/{item_id}/versions/{version_id}"): _client_spec("ops_read"),
    ("POST", "/api/v1/clients/{client_id}/content/items/{item_id}/versions/{version_id}/claims/{claim_index}/verify"): _client_spec(
        "ops_write", {"action": "verify", "note": "checked"}
    ),
    ("GET", "/api/v1/clients/{client_id}/content/approvals"): _client_spec("ops_read"),
    ("POST", "/api/v1/clients/{client_id}/content/approvals/{approval_id}/action"): _client_spec(
        "approver_write", {"action": "approve", "comment": "ok"}
    ),
    ("POST", "/api/v1/clients/{client_id}/content-items/{item_id}/publish"): _client_spec("ops_write", {}),
    ("GET", "/api/v1/clients/{client_id}/publications"): _client_spec("ops_read"),
    ("GET", "/api/v1/clients/{client_id}/publish-targets"): _client_spec("ops_read"),
    ("POST", "/api/v1/clients/{client_id}/publish-targets"): _client_spec(
        "ops_write", {"kind": "feeds", "name": "TargetIso", "config": {}}
    ),
    ("GET", "/api/v1/clients/{client_id}/publish-targets/{target_id}"): _client_spec("ops_read"),
    ("PATCH", "/api/v1/clients/{client_id}/publish-targets/{target_id}"): _client_spec("ops_write", {"name": "Updated"}),
    ("DELETE", "/api/v1/clients/{client_id}/publish-targets/{target_id}"): _client_spec("ops_write"),
    ("POST", "/api/v1/clients/{client_id}/publish-targets/{target_id}/test"): _client_spec("ops_write", {}),
    # Edge Telemetry & llms.txt
    ("GET", "/api/v1/clients/{client_id}/edge/bot-telemetry"): _client_spec("ops_read"),
    ("GET", "/api/v1/clients/{client_id}/edge/llms-txt"): _client_spec("ops_read"),
    # Fix queue
    ("GET", "/api/v1/clients/{client_id}/fix/issues"): _client_spec("ops_read"),
    ("POST", "/api/v1/clients/{client_id}/fix/issues/{issue_key}/apply"): _client_spec("ops_write", {}),
    ("POST", "/api/v1/clients/{client_id}/fix/issues/{issue_key}/draft"): _client_spec("ops_write", {}),
    ("POST", "/api/v1/clients/{client_id}/fix/issues/{issue_key}/mark"): _client_spec(
        "ops_write", {"status": "ignored", "reason": "isolation check"}
    ),
    ("POST", "/api/v1/clients/{client_id}/fix/issues/{issue_key}/verify"): _client_spec("ops_write", {}),
    # Gaps
    ("GET", "/api/v1/clients/{client_id}/gaps"): _client_spec("ops_read"),
    ("GET", "/api/v1/clients/{client_id}/gaps/{gap_id}"): _client_spec("ops_read"),
    ("PATCH", "/api/v1/clients/{client_id}/gaps/{gap_id}"): _client_spec("ops_write", {"status": "open"}),
    # Integrations
    ("GET", "/api/v1/clients/{client_id}/integrations/status"): _client_spec("ops_read"),
    ("POST", "/api/v1/clients/{client_id}/integrations/service-account"): _client_spec(
        "ops_write", {"json_text": "{}"}
    ),
    ("GET", "/api/v1/clients/{client_id}/integrations/oauth/start"): _client_spec("ops_read", params={"provider": "gsc"}),
    ("POST", "/api/v1/clients/{client_id}/integrations/oauth/callback"): _client_spec(
        "ops_write", {"auth_code": "c", "state": "s"}
    ),
    ("GET", "/api/v1/clients/{client_id}/integrations/properties"): _client_spec("ops_read"),
    ("POST", "/api/v1/clients/{client_id}/integrations/select-property"): _client_spec(
        "ops_write", {"provider": "ga4", "account_ref": "123456"}
    ),
    ("POST", "/api/v1/clients/{client_id}/integrations/ga4/test"): _client_spec("ops_write", {"property_id": "123456"}),
    ("POST", "/api/v1/clients/{client_id}/integrations/connect-demo"): _client_spec("ops_write", {}),
    ("POST", "/api/v1/clients/{client_id}/integrations/archive-synthetic"): _client_spec("ops_write", {}),
    ("DELETE", "/api/v1/clients/{client_id}/integrations/{provider}"): _client_spec("ops_write"),
    # Memos
    ("GET", "/api/v1/clients/{client_id}/memos"): _client_spec("ops_read"),
    ("POST", "/api/v1/clients/{client_id}/memos/generate"): _client_spec("ops_write", {}),
    ("GET", "/api/v1/clients/{client_id}/memos/{memo_id}"): _client_spec("ops_read"),
    ("POST", "/api/v1/clients/{client_id}/memos/{memo_id}/decide"): _client_spec("approver_write", {"action": "approve"}),
    ("GET", "/api/v1/clients/{client_id}/memos/{memo_id}/export"): _client_spec("ops_read"),
    ("POST", "/api/v1/clients/{client_id}/memos/{memo_id}/publish"): _client_spec("ops_write", {}),
    # Onboarding
    ("GET", "/api/v1/clients/{client_id}/onboarding/proposals"): _client_spec("ops_read"),
    ("POST", "/api/v1/clients/{client_id}/onboarding/propose"): _client_spec("ops_write", {}),
    ("POST", "/api/v1/clients/{client_id}/onboarding/apply-proposals"): _client_spec("ops_write", {}),
    ("POST", "/api/v1/clients/{client_id}/onboarding/auto-calibrate"): _client_spec("ops_write", {}),
    # Outreach
    ("POST", "/api/v1/clients/{client_id}/outreach/discover"): _client_spec("ops_write", {}),
    ("GET", "/api/v1/clients/{client_id}/outreach/targets"): _client_spec("ops_read"),
    ("POST", "/api/v1/clients/{client_id}/outreach/targets"): _client_spec("ops_write", {"domain": "pub.example"}),
    ("GET", "/api/v1/clients/{client_id}/outreach/targets/{target_id}"): _client_spec("ops_read"),
    ("POST", "/api/v1/clients/{client_id}/outreach/targets/{target_id}/draft-pitch"): _client_spec("ops_write", {}),
    ("GET", "/api/v1/clients/{client_id}/outreach/targets/{target_id}/messages"): _client_spec("ops_read"),
    ("POST", "/api/v1/clients/{client_id}/outreach/targets/{target_id}/messages"): _client_spec(
        "ops_write", {"subject": "Hi", "body": "Hello"}
    ),
    ("POST", "/api/v1/clients/{client_id}/outreach/targets/{target_id}/messages/{message_id}/send"): _client_spec(
        "ops_write", {}
    ),
    ("POST", "/api/v1/clients/{client_id}/outreach/messages/{message_id}/dispatch"): _client_spec("ops_write", {}),
    # Prompts & Research
    ("GET", "/api/v1/clients/{client_id}/prompts"): _client_spec("ops_read"),
    ("POST", "/api/v1/clients/{client_id}/prompts"): _client_spec("ops_write", {"text": "Prompt Iso", "engines": ["chatgpt"]}),
    ("GET", "/api/v1/clients/{client_id}/prompts/export-csv"): _client_spec("ops_read"),
    ("POST", "/api/v1/clients/{client_id}/prompts/import-csv"): _client_spec("ops_write", {"csv_text": "text\nHello"}),
    ("PATCH", "/api/v1/clients/{client_id}/prompts/{prompt_id}"): _client_spec("ops_write", {"is_active": True}),
    ("GET", "/api/v1/clients/{client_id}/prompts/{prompt_id}/answers"): _client_spec("ops_read"),
    ("GET", "/api/v1/clients/{client_id}/prompts/{prompt_id}/series"): _client_spec("ops_read"),
    ("GET", "/api/v1/clients/{client_id}/research/candidates"): _client_spec("ops_read"),
    ("POST", "/api/v1/clients/{client_id}/research/generate"): _client_spec("ops_write", {"count": 1}),
    ("POST", "/api/v1/clients/{client_id}/research/candidates/{candidate_id}/accept"): _client_spec("ops_write", {}),
    ("POST", "/api/v1/clients/{client_id}/research/candidates/{candidate_id}/reject"): _client_spec("ops_write", {}),
    # Refresh & Third-party
    ("GET", "/api/v1/clients/{client_id}/refresh/proposals"): _client_spec("ops_read"),
    ("POST", "/api/v1/clients/{client_id}/refresh/scan"): _client_spec("ops_write", {}),
    ("GET", "/api/v1/clients/{client_id}/refresh/proposals/{proposal_id}"): _client_spec("ops_read"),
    ("POST", "/api/v1/clients/{client_id}/refresh/proposals/{proposal_id}/decide"): _client_spec(
        "approver_write", {"action": "approve"}
    ),
    ("GET", "/api/v1/clients/{client_id}/third-party/tasks"): _client_spec("ops_read"),
    ("POST", "/api/v1/clients/{client_id}/third-party/tasks"): _client_spec(
        "ops_write", {"platform": "g2", "title": "Task"}
    ),
    ("GET", "/api/v1/clients/{client_id}/third-party/tasks/{task_id}"): _client_spec("ops_read"),
    ("PATCH", "/api/v1/clients/{client_id}/third-party/tasks/{task_id}"): _client_spec("ops_write", {"status": "open"}),
    ("DELETE", "/api/v1/clients/{client_id}/third-party/tasks/{task_id}"): _client_spec("ops_write"),
    ("POST", "/api/v1/clients/{client_id}/third-party/tasks/{task_id}/draft"): _client_spec("ops_write", {}),
    ("POST", "/api/v1/clients/{client_id}/third-party/tasks/{task_id}/generate-draft"): _client_spec("ops_write", {}),
    # Portal
    ("GET", "/api/v1/portal/me"): {"scope": "portal", "category": "read"},
    ("GET", "/api/v1/portal/dashboard"): {"scope": "portal", "category": "read"},
    ("GET", "/api/v1/portal/approvals"): {"scope": "portal", "category": "read"},
    ("POST", "/api/v1/portal/approvals/{approval_id}/decide"): {"scope": "portal_approve", "category": "approval"},
    ("GET", "/api/v1/portal/content"): {"scope": "portal", "category": "read"},
    ("GET", "/api/v1/portal/settings"): {"scope": "portal", "category": "read"},
    # Reports
    ("GET", "/api/v1/reports/{client_id}"): {"scope": "report_client", "category": "read"},
    ("POST", "/api/v1/reports/{client_id}/generate"): {"scope": "report_client", "category": "ops_write"},
    ("GET", "/api/v1/reports/{report_id}/export"): {"scope": "report_id", "category": "read"},
    # Storage
    ("GET", "/api/v1/storage/status"): {"scope": "storage_ops", "category": "read"},
    ("POST", "/api/v1/storage/presigned-url"): {"scope": "storage_presign", "category": "ops_write"},
    ("GET", "/api/v1/storage/artifacts/{artifact_key}"): {"scope": "storage_get", "category": "ops_read"},
    # Admin
    ("GET", "/api/v1/admin/users"): {"scope": "admin_strict", "category": "read"},
    ("POST", "/api/v1/admin/users"): {"scope": "admin_strict", "category": "write"},
    ("PATCH", "/api/v1/admin/users/{user_id}"): {"scope": "admin_user_id", "category": "write"},
    ("DELETE", "/api/v1/admin/users/{user_id}"): {"scope": "admin_user_id", "category": "write"},
    ("GET", "/api/v1/admin/audit-logs"): {"scope": "admin_strict", "category": "read"},
    ("GET", "/api/v1/admin/agent-runs"): {"scope": "admin_strict", "category": "read"},
    ("GET", "/api/v1/admin/spend"): {"scope": "admin_strict", "category": "read"},
    ("GET", "/api/v1/admin/metrics"): {"scope": "admin_strict", "category": "read"},
    ("GET", "/api/v1/admin/billing-limits"): {"scope": "admin_strict", "category": "read"},
    ("GET", "/api/v1/admin/clients/{client_id}/billing-limits"): {"scope": "admin_client_id", "category": "read"},
    ("PATCH", "/api/v1/admin/clients/{client_id}/billing-limits"): {"scope": "admin_client_id", "category": "write"},
    ("GET", "/api/v1/admin/engine-status"): {"scope": "admin_strict", "category": "read"},
    ("POST", "/api/v1/admin/reparse"): {"scope": "admin_reparse", "category": "write"},
    ("GET", "/api/v1/admin/model-releases"): {"scope": "admin_ops_read", "category": "read"},
    ("POST", "/api/v1/admin/model-releases/check"): {"scope": "admin_strict", "category": "write"},
    ("POST", "/api/v1/admin/model-releases/rebaseline"): {"scope": "admin_rebaseline", "category": "write"},
    ("GET", "/api/v1/admin/model-releases/summary"): {"scope": "admin_ops_read", "category": "read"},
    ("POST", "/api/v1/admin/model-releases/{release_id}/rebaseline"): {"scope": "admin_strict", "category": "write"},
    ("GET", "/api/v1/admin/daemon/status"): {"scope": "admin_ops_read", "category": "read"},
    ("POST", "/api/v1/admin/daemon/trigger"): {"scope": "admin_strict", "category": "write"},
    ("GET", "/api/v1/admin/maintenance/tables"): {"scope": "admin_ops_read", "category": "read"},
    ("POST", "/api/v1/admin/maintenance/prune"): {"scope": "admin_prune", "category": "write"},
    ("POST", "/api/v1/admin/maintenance/reencrypt"): {"scope": "admin_strict", "category": "write"},
}


@pytest.fixture(scope="module")
def client() -> Iterator[TestClient]:
    with TestClient(app) as c:
        yield c
        assert c.portal is not None
        c.portal.call(engine.dispose)


@pytest.fixture(scope="module")
def two_tenant_world(client: TestClient) -> Iterator[dict[str, Any]]:
    """Seed Org A (A1, A2) and Org B (B1, B2) with all 6 roles and nested entities."""
    conn = psycopg2.connect(get_admin_dsn())
    conn.autocommit = True
    cur = conn.cursor()

    org_a = str(uuid4())
    org_b = str(uuid4())
    c_a1, c_a2 = str(uuid4()), str(uuid4())
    c_b1, c_b2 = str(uuid4()), str(uuid4())

    cur.execute("INSERT INTO organizations (id, name, slug) VALUES (%s, 'Iso Org A', %s)", (org_a, f"iso-a-{org_a[:8]}"))
    cur.execute("INSERT INTO organizations (id, name, slug) VALUES (%s, 'Iso Org B', %s)", (org_b, f"iso-b-{org_b[:8]}"))

    for cid, oid, name, dom in [
        (c_a1, org_a, "Client A1", "a1.example"),
        (c_a2, org_a, "Client A2", "a2.example"),
        (c_b1, org_b, "Client B1", "b1.example"),
        (c_b2, org_b, "Client B2", "b2.example"),
    ]:
        cur.execute(
            "INSERT INTO clients (id, org_id, name, primary_domain, is_demo) VALUES (%s, %s, %s, %s, FALSE)",
            (cid, oid, name, dom),
        )

    users: dict[str, tuple[str, str]] = {}
    for key, role, target_org, target_client in [
        ("owner_a", "owner", org_a, None),
        ("admin_a", "admin", org_a, None),
        ("strategist_a", "strategist", org_a, None),
        ("editor_a", "editor", org_a, None),
        ("approver_a1", "client_approver", None, c_a1),
        ("viewer_a1", "client_viewer", None, c_a1),
        ("owner_b", "owner", org_b, None),
    ]:
        uid = str(uuid4())
        email = f"iso_{key}_{uid[:6]}@example.com"
        cur.execute("INSERT INTO auth.users (id, email, email_verified) VALUES (%s, %s, true)", (uid, email))
        if target_org:
            cur.execute("INSERT INTO org_members (org_id, user_id, role) VALUES (%s, %s, %s)", (target_org, uid, role))
        else:
            cur.execute("INSERT INTO client_members (client_id, user_id, role) VALUES (%s, %s, %s)", (target_client, uid, role))
        users[key] = (uid, email)

    def _seed_nested(cid: str, oid: str, owner_uid: str) -> dict[str, str]:
        ids: dict[str, str] = {"client_id": cid}
        ids["persona_id"] = str(uuid4())
        cur.execute("INSERT INTO personas (id, client_id, name, description) VALUES (%s, %s, 'Buyer', 'ICP')", (ids["persona_id"], cid))
        ids["competitor_id"] = str(uuid4())
        cur.execute("INSERT INTO competitors (id, client_id, name, domain) VALUES (%s, %s, 'Rival', 'rival.example')", (ids["competitor_id"], cid))
        ids["alias_id"] = str(uuid4())
        cur.execute("INSERT INTO brand_aliases (id, client_id, alias) VALUES (%s, %s, 'AliasX')", (ids["alias_id"], cid))
        ids["chunk_id"] = str(uuid4())
        cur.execute("INSERT INTO brand_memory_chunks (id, client_id, source, title, content) VALUES (%s, %s, 'site', 'T', 'Body text')", (ids["chunk_id"], cid))
        ids["prompt_id"] = str(uuid4())
        cur.execute("INSERT INTO prompts (id, client_id, text, engines) VALUES (%s, %s, 'Best platform?', ARRAY['chatgpt']::engine_t[])", (ids["prompt_id"], cid))
        ids["gap_id"] = str(uuid4())
        cur.execute("INSERT INTO gaps (id, client_id, prompt_id, gap_type, details, status) VALUES (%s, %s, %s, 'absent', '{}'::jsonb, 'open')", (ids["gap_id"], cid, ids["prompt_id"]))
        ids["audit_id"] = str(uuid4())
        cur.execute("INSERT INTO audits (id, client_id, score, summary) VALUES (%s, %s, 80, '{}'::jsonb)", (ids["audit_id"], cid))
        ids["finding_id"] = str(uuid4())
        cur.execute("INSERT INTO audit_findings (id, audit_id, client_id, category, severity, url, rule, detail) VALUES (%s, %s, %s, 'meta', 'high', 'https://a.example', 'missing_description', 'desc')", (ids["finding_id"], ids["audit_id"], cid))
        ids["brief_id"] = str(uuid4())
        cur.execute("INSERT INTO content_briefs (id, client_id, title, status) VALUES (%s, %s, 'IsoBrief', 'briefed')", (ids["brief_id"], cid))
        ids["item_id"] = str(uuid4())
        ids["version_id"] = str(uuid4())
        cur.execute("INSERT INTO content_items (id, client_id, brief_id, slug, type, status) VALUES (%s, %s, %s, %s, 'article', 'client_review')", (ids["item_id"], cid, ids["brief_id"], f"slug-{ids['item_id'][:6]}"))
        cur.execute("INSERT INTO content_versions (id, content_item_id, client_id, version_no, title, body_md, author_kind, claims) VALUES (%s, %s, %s, 1, 'T', 'Body', 'human', '[]'::jsonb)", (ids["version_id"], ids["item_id"], cid))
        cur.execute("UPDATE content_items SET current_version_id = %s WHERE id = %s", (ids["version_id"], ids["item_id"]))
        ids["approval_id"] = str(uuid4())
        cur.execute("INSERT INTO approvals (id, client_id, subject_type, subject_id, status) VALUES (%s, %s, 'content_version', %s, 'pending')", (ids["approval_id"], cid, ids["version_id"]))
        ids["target_id"] = str(uuid4())
        cur.execute("INSERT INTO publish_targets (id, client_id, kind, status, name) VALUES (%s, %s, 'feeds', 'active', 'FeedTarget')", (ids["target_id"], cid))
        ids["memo_id"] = str(uuid4())
        cur.execute("INSERT INTO memos (id, client_id, period_start, period_end, status) VALUES (%s, %s, CURRENT_DATE - 7, CURRENT_DATE, 'draft')", (ids["memo_id"], cid))
        ids["report_id"] = str(uuid4())
        cur.execute("INSERT INTO executive_reports (id, client_id, generated_by, title, report_type, metrics_summary, content_html) VALUES (%s, %s, %s, 'Rpt', 'visibility_audit', '{}'::jsonb, '<h1>R</h1>')", (ids["report_id"], cid, owner_uid))
        ids["task_id"] = str(uuid4())
        cur.execute("INSERT INTO third_party_tasks (id, client_id, platform, thread_title, status) VALUES (%s, %s, 'g2', 'Profile', 'open')", (ids["task_id"], cid))
        domain_id = str(uuid4())
        cur.execute("INSERT INTO domains (id, domain, domain_type) VALUES (%s, %s, 'publisher') ON CONFLICT (domain) DO NOTHING", (domain_id, f"blog-{cid[:6]}.example"))
        cur.execute("SELECT id FROM domains WHERE domain = %s", (f"blog-{cid[:6]}.example",))
        domain_id = str(cur.fetchone()[0])
        ids["outreach_target_id"] = str(uuid4())
        cur.execute("INSERT INTO outreach_targets (id, client_id, domain_id, status) VALUES (%s, %s, %s, 'candidate')", (ids["outreach_target_id"], cid, domain_id))
        ids["message_id"] = str(uuid4())
        cur.execute("INSERT INTO outreach_messages (id, target_id, client_id, subject, body) VALUES (%s, %s, %s, 'Hi', 'Body')", (ids["message_id"], ids["outreach_target_id"], cid))
        ids["proposal_id"] = str(uuid4())
        cur.execute("INSERT INTO refresh_proposals (id, content_item_id, client_id, reason, status) VALUES (%s, %s, %s, '{\"type\": \"decay\"}'::jsonb, 'pending')", (ids["proposal_id"], ids["item_id"], cid))
        ids["candidate_id"] = str(uuid4())
        cur.execute("INSERT INTO prompt_candidates (id, client_id, text, generator, status) VALUES (%s, %s, 'Cand?', 'manual', 'pending')", (ids["candidate_id"], cid))
        ids["comp_candidate_id"] = str(uuid4())
        cur.execute("INSERT INTO competitor_candidates (id, client_id, name, domain, source_type, status) VALUES (%s, %s, 'CandComp', 'cc.example', 'operator', 'proposed')", (ids["comp_candidate_id"], cid))
        ids["rule_id"] = str(uuid4())
        cur.execute("INSERT INTO ai_referral_rules (id, client_id, engine, pattern) VALUES (%s, %s, 'perplexity', 'perplexity') ON CONFLICT DO NOTHING", (ids["rule_id"], cid))
        cur.execute("SELECT id FROM ai_referral_rules WHERE client_id = %s LIMIT 1", (cid,))
        ids["rule_id"] = str(cur.fetchone()[0])
        ids["invite_id"] = str(uuid4())
        cur.execute("INSERT INTO user_invitations (id, org_id, email, role, client_ids, token_hash, invited_by, expires_at) VALUES (%s, %s, %s, 'client_viewer', ARRAY[%s]::uuid[], %s, %s, now() + interval '1 day')", (ids["invite_id"], oid, f"inv_{cid[:6]}@example.com", cid, uuid4().hex, owner_uid))
        return ids

    nested_a1 = _seed_nested(c_a1, org_a, users["owner_a"][0])
    nested_b1 = _seed_nested(c_b1, org_b, users["owner_b"][0])

    # Create tokens via dev-login for every role
    tokens: dict[str, str] = {}
    for key, (_, email) in users.items():
        r = client.post("/api/v1/auth/dev-login", json={"email": email})
        assert r.status_code == 200, r.text
        tokens[key] = str(r.json()["access_token"])

    world = {
        "org_a": org_a,
        "org_b": org_b,
        "c_a1": c_a1,
        "c_a2": c_a2,
        "c_b1": c_b1,
        "c_b2": c_b2,
        "users": users,
        "tokens": tokens,
        "a1": nested_a1,
        "b1": nested_b1,
    }
    yield world

    # Cleanup
    for oid in (org_a, org_b):
        cur.execute("DELETE FROM organizations WHERE id = %s", (oid,))
    for uid, _ in users.values():
        cur.execute("DELETE FROM auth.users WHERE id = %s", (uid,))
    conn.close()


def _fill_path(path: str, ids: dict[str, str], *, override_client: str | None = None) -> str:
    """Substitute all OpenAPI path parameters with concrete tenant IDs."""
    mapping = {
        "client_id": override_client or ids["client_id"],
        "audit_id": ids["audit_id"],
        "finding_id": ids["finding_id"],
        "rule_id": ids["rule_id"],
        "alias_id": ids["alias_id"],
        "chunk_id": ids["chunk_id"],
        "competitor_id": ids["competitor_id"],
        "candidate_id": ids["comp_candidate_id"] if "/competitors/" in path else ids["candidate_id"],
        "brief_id": ids["brief_id"],
        "item_id": ids["item_id"],
        "version_id": ids["version_id"],
        "claim_index": "0",
        "approval_id": ids["approval_id"],
        "target_id": ids["outreach_target_id"] if "/outreach/" in path else ids["target_id"],
        "issue_key": "missing_description:a.example",
        "gap_id": ids["gap_id"],
        "provider": "ga4",
        "memo_id": ids["memo_id"],
        "message_id": ids["message_id"],
        "persona_id": ids["persona_id"],
        "prompt_id": ids["prompt_id"],
        "proposal_id": ids["proposal_id"],
        "task_id": ids["task_id"],
        "report_id": ids["report_id"],
        "invite_id": ids["invite_id"],
        "user_id": ids.get("target_uid", str(UUID(int=0))),
        "release_id": str(UUID(int=0)),
        "artifact_key": f"reports/{ids['client_id']}/{ids['report_id']}.html",
    }
    out = path
    for k, v in mapping.items():
        out = out.replace("{" + k + "}", v)
    assert "{" not in out, f"Unresolved placeholder in path {out}"
    return out


def test_openapi_schema_has_no_uncovered_routes() -> None:
    """Fail loudly whenever a new FastAPI route is added without an isolation entry or public justification."""
    spec = app.openapi()
    openapi_routes: set[tuple[str, str]] = {
        (method.upper(), path)
        for path, methods in spec["paths"].items()
        for method in methods
        if method.lower() in {"get", "post", "put", "patch", "delete"}
    }
    covered = set(ROUTE_SPECS.keys()) | set(PUBLIC_ALLOWLIST.keys())
    uncovered = sorted(openapi_routes - covered)
    stale = sorted(covered - openapi_routes)
    assert not uncovered, f"Uncovered FastAPI route(s) missing from tenant isolation manifest: {uncovered}"
    assert not stale, f"Stale route(s) in manifest no longer exist in FastAPI OpenAPI: {stale}"


def test_public_routes_enforce_signatures_and_service_tokens(client: TestClient, two_tenant_world: dict[str, Any]) -> None:
    b1 = two_tenant_world["c_b1"]
    # Service-to-service routes reject unauthenticated callers
    assert client.get(f"/api/v1/clients/{b1}/edge/search", params={"q": "test"}).status_code in (401, 503)
    assert client.post(
        f"/api/v1/clients/{b1}/edge/bot-hit",
        json={"bot_name": "GPTBot", "path": "/feeds/index.html"},
    ).status_code in (401, 503)
    # Signed artifact PUT rejects unsigned callers
    assert client.put(f"/api/v1/storage/artifacts/reports/{b1}/draft.html", content=b"bad").status_code == 403
    # Public /feeds rejects unpublished client content
    assert client.get(f"/feeds/{b1}/index.html").status_code == 404


def test_exhaustive_cross_tenant_and_rbac_isolation(
    client: TestClient, two_tenant_world: dict[str, Any]
) -> None:
    w = two_tenant_world
    tokens = w["tokens"]
    h_owner_a = {"Authorization": f"Bearer {tokens['owner_a']}"}
    h_owner_b = {"Authorization": f"Bearer {tokens['owner_b']}"}
    h_viewer_a1 = {"Authorization": f"Bearer {tokens['viewer_a1']}"}
    h_approver_a1 = {"Authorization": f"Bearer {tokens['approver_a1']}"}
    h_strat_a = {"Authorization": f"Bearer {tokens['strategist_a']}"}
    h_editor_a = {"Authorization": f"Bearer {tokens['editor_a']}"}

    # 1. All /clients/{client_id}... routes (cross-org, cross-client, nested IDOR, viewer/approver RBAC)
    for (method, path), spec in ROUTE_SPECS.items():
        if spec["scope"] != "client":
            continue
        payload = spec.get("payload")
        params = spec.get("params")
        cat = spec["category"]

        # 1a. Org A owner CANNOT read/write/delete/trigger ANY Client B1 endpoint
        url_b1 = _fill_path(path, w["b1"])
        r_cross = client.request(method, url_b1, headers=h_owner_a, json=payload, params=params)
        assert r_cross.status_code in (403, 404), (
            f"Cross-org breach for owner_a on {method} {path}: {r_cross.status_code} {r_cross.text}"
        )

        # 1b. Org B owner CANNOT touch Client A1
        url_a1 = _fill_path(path, w["a1"])
        r_cross_b = client.request(method, url_a1, headers=h_owner_b, json=payload, params=params)
        assert r_cross_b.status_code in (403, 404), (
            f"Cross-org breach for owner_b on {method} {path}: {r_cross_b.status_code} {r_cross_b.text}"
        )

        # 1c. Client Viewer on A1 CANNOT touch sibling Client A2 (same org!)
        url_a2 = _fill_path(path, w["a1"], override_client=w["c_a2"])
        r_sib = client.request(method, url_a2, headers=h_viewer_a1, json=payload, params=params)
        assert r_sib.status_code in (403, 404), (
            f"Cross-client sibling breach for viewer_a1 on {method} {path} (A2): {r_sib.status_code}"
        )

        # 1d. Client Approver on A1 CANNOT touch sibling Client A2 (same org!)
        r_app_sib = client.request(method, url_a2, headers=h_approver_a1, json=payload, params=params)
        assert r_app_sib.status_code in (403, 404), (
            f"Cross-client sibling breach for approver_a1 on {method} {path} (A2): {r_app_sib.status_code}"
        )

        # 1e. Client Viewer CANNOT mutate ANY route even on assigned Client A1
        if method in ("POST", "PUT", "PATCH", "DELETE"):
            r_vm = client.request(method, url_a1, headers=h_viewer_a1, json=payload, params=params)
            assert r_vm.status_code == 403, (
                f"Viewer mutation allowed on {method} {path} (A1): {r_vm.status_code} {r_vm.text}"
            )

            # 1f. Client Approver CANNOT mutate ops_write routes even on A1
            if cat == "ops_write":
                r_am = client.request(method, url_a1, headers=h_approver_a1, json=payload, params=params)
                assert r_am.status_code == 403, (
                    f"Approver allowed ops_write {method} {path} (A1): {r_am.status_code} {r_am.text}"
                )

        # 1g. Nested-ID IDOR check: Client A1 URL combined with Client B1 nested ID MUST fail
        if any(
            nid in path
            for nid in (
                "{audit_id}",
                "{finding_id}",
                "{brief_id}",
                "{item_id}",
                "{version_id}",
                "{approval_id}",
                "{target_id}",
                "{gap_id}",
                "{memo_id}",
                "{message_id}",
                "{persona_id}",
                "{prompt_id}",
                "{proposal_id}",
                "{task_id}",
                "{competitor_id}",
                "{candidate_id}",
                "{alias_id}",
                "{chunk_id}",
                "{rule_id}",
            )
        ):
            url_idor = _fill_path(path, w["b1"], override_client=w["c_a1"])
            r_idor = client.request(method, url_idor, headers=h_owner_a, json=payload, params=params)
            assert r_idor.status_code in (400, 403, 404), (
                f"Nested IDOR succeeded on {method} {path} with A1 + B1 nested id: {r_idor.status_code} {r_idor.text}"
            )

    # 2. Root /clients list scoping & creation gate
    list_a = client.get("/api/v1/clients", headers=h_owner_a)
    assert list_a.status_code == 200
    a_ids = {c["id"] for c in list_a.json()}
    assert w["c_a1"] in a_ids and w["c_b1"] not in a_ids

    # Client portal users cannot access the agency /clients list (ops-only -> 403)
    list_v = client.get("/api/v1/clients", headers=h_viewer_a1)
    assert list_v.status_code == 403
    list_ap = client.get("/api/v1/clients", headers=h_approver_a1)
    assert list_ap.status_code == 403

    assert client.post("/api/v1/clients", headers=h_viewer_a1, json={"name": "X", "primary_domain": "x.example"}).status_code == 403
    assert client.post("/api/v1/clients", headers=h_approver_a1, json={"name": "X", "primary_domain": "x.example"}).status_code == 403

    # 3. Portal routes isolation (A1 viewer/approver cannot read/decide B1 or A2; viewer cannot decide)
    for portal_get in ("/api/v1/portal/dashboard", "/api/v1/portal/approvals", "/api/v1/portal/content", "/api/v1/portal/settings"):
        assert client.get(portal_get, headers=h_viewer_a1, params={"client_id": w["c_b1"]}).status_code == 403
        assert client.get(portal_get, headers=h_viewer_a1, params={"client_id": w["c_a2"]}).status_code == 403
        assert client.get(portal_get, headers=h_approver_a1, params={"client_id": w["c_b1"]}).status_code == 403
        assert client.get(portal_get, headers=h_owner_a, params={"client_id": w["c_b1"]}).status_code == 403

    assert client.get("/api/v1/portal/me", headers=h_viewer_a1).status_code == 200
    assert client.post(
        f"/api/v1/portal/approvals/{w['a1']['approval_id']}/decide",
        headers=h_viewer_a1,
        json={"decision": "approved"},
    ).status_code == 403
    assert client.post(
        f"/api/v1/portal/approvals/{w['b1']['approval_id']}/decide",
        headers=h_approver_a1,
        json={"decision": "approved"},
    ).status_code in (403, 404)

    # 4. Reports isolation
    assert client.get(f"/api/v1/reports/{w['c_b1']}", headers=h_owner_a).status_code == 403
    assert client.post(f"/api/v1/reports/{w['c_b1']}/generate", headers=h_owner_a, json={}).status_code == 403
    assert client.post(f"/api/v1/reports/{w['c_a1']}/generate", headers=h_viewer_a1, json={}).status_code == 403
    assert client.get(f"/api/v1/reports/{w['b1']['report_id']}/export", headers=h_owner_a).status_code == 403
    assert client.get(f"/api/v1/reports/{w['b1']['report_id']}/export", headers=h_viewer_a1).status_code == 403

    # 5. Storage isolation
    assert client.get("/api/v1/storage/status", headers=h_viewer_a1).status_code == 403
    assert client.post(
        "/api/v1/storage/presigned-url",
        headers=h_owner_a,
        json={"key": f"reports/{w['c_b1']}/{w['b1']['report_id']}.html", "operation": "get_object"},
    ).status_code == 403
    assert client.get(
        f"/api/v1/storage/artifacts/reports/{w['c_b1']}/{w['b1']['report_id']}.html",
        headers=h_owner_a,
    ).status_code == 403

    # 6. Admin & Invite routes isolation across roles and organizations
    for role_hdr in (h_viewer_a1, h_approver_a1, h_editor_a, h_strat_a):
        assert client.get("/api/v1/admin/users", headers=role_hdr).status_code == 403
        assert client.get("/api/v1/admin/audit-logs", headers=role_hdr).status_code == 403
        assert client.get("/api/v1/admin/spend", headers=role_hdr).status_code == 403
        assert client.get("/api/v1/admin/billing-limits", headers=role_hdr).status_code == 403
        assert client.post("/api/v1/admin/maintenance/reencrypt", headers=role_hdr).status_code == 403

    # Cross-org admin user / client / invite mutations blocked for owner_a
    assert client.get(f"/api/v1/admin/clients/{w['c_b1']}/billing-limits", headers=h_owner_a).status_code == 403
    assert client.patch(
        f"/api/v1/admin/clients/{w['c_b1']}/billing-limits",
        headers=h_owner_a,
        json={"max_prompts": 99},
    ).status_code == 403
    assert client.patch(
        f"/api/v1/admin/users/{w['users']['owner_b'][0]}",
        headers=h_owner_a,
        json={"role": "editor"},
    ).status_code == 403
    assert client.post(
        "/api/v1/admin/reparse",
        headers=h_owner_a,
        json={"client_id": w["c_b1"]},
    ).status_code == 403
    assert client.post(
        "/api/v1/admin/model-releases/rebaseline",
        headers=h_owner_a,
        json={"client_id": w["c_b1"]},
    ).status_code == 403
    assert client.post(
        "/api/v1/admin/maintenance/prune",
        headers=h_owner_a,
        json={"client_id": w["c_b1"]},
    ).status_code == 403
    assert client.post(
        "/api/v1/auth/invitations",
        headers=h_owner_a,
        json={"email": "x@example.com", "role": "client_viewer", "client_ids": [w["c_b1"]]},
    ).status_code == 403
    assert client.post(
        f"/api/v1/auth/invitations/{w['b1']['invite_id']}/revoke",
        headers=h_owner_a,
    ).status_code == 404
    assert client.post(
        "/api/v1/auth/invitations",
        headers=h_strat_a,
        json={"email": "x@example.com", "role": "owner"},
    ).status_code == 403
