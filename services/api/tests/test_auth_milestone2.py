"""Milestone 2 tests: Real Auth, httpOnly Cookies, CSRF, Refresh Rotation, Invitations, Lockout & Audit."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlparse
from uuid import uuid4

import psycopg2
import pytest
from fastapi.testclient import TestClient
from jose import jwt
from services.api.app.config import settings
from services.api.app.db import engine
from services.api.app.mailer import DEV_MAIL_OUTBOX
from services.api.app.main import app
from services.api.tests.conftest import CLIENT_A_ID, CLIENT_B_ID, ORG_A_ID, get_admin_dsn


@pytest.fixture(scope="module")
def client() -> Iterator[TestClient]:
    with TestClient(app) as c:
        yield c
        assert c.portal is not None
        c.portal.call(engine.dispose)


def _bearer(c: TestClient, email: str = "user_a@test.com") -> str:
    res = c.post("/api/v1/auth/dev-login", json={"email": email})
    assert res.status_code == 200, res.text
    return str(res.json()["access_token"])


def _extract_token_from_outbox(email: str, kind: str) -> str:
    matches = [m for m in DEV_MAIL_OUTBOX if m.to_email.lower() == email.lower() and m.kind == kind]
    assert matches, f"Expected email kind={kind} for {email} in DEV_MAIL_OUTBOX"
    url = matches[-1].action_url
    parsed = urlparse(url)
    qs = parse_qs(parsed.query)
    assert "token" in qs and qs["token"][0]
    return qs["token"][0]


def test_signup_verify_login_cookies_csrf_refresh_and_logout_all(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    DEV_MAIL_OUTBOX.clear()
    email = f"owner_{uuid4().hex[:8]}@example.com"
    password = "Correct-Horse-Battery-99!"

    # 1. Sign up (never exposes dev_action_url in production or test mode)
    monkeypatch.setattr(settings, "environment", "test")
    res = client.post(
        "/api/v1/auth/signup",
        json={"email": email, "password": password, "full_name": "Alex Rivera", "org_name": "Northwind Labs"},
    )
    assert res.status_code == 201, res.text
    signup_body = res.json()
    assert signup_body["status"] == "verification_required"
    assert signup_body["email_verified"] is False
    assert signup_body["dev_action_url"] is None

    # In production, resend-verification & forgot-password also keep dev_action_url hidden
    monkeypatch.setattr(settings, "environment", "production")
    assert settings.effective_cookie_secure is True
    resend_prod = client.post("/api/v1/auth/resend-verification", json={"email": email})
    assert resend_prod.status_code == 200
    assert resend_prod.json()["dev_action_url"] is None
    monkeypatch.setattr(settings, "environment", "test")

    # 2. Unverified login is blocked (403)
    pre_login = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert pre_login.status_code == 403

    # 3. Verify email via single-use outbox token
    verify_tok = _extract_token_from_outbox(email, "email_verify")
    ver_res = client.post("/api/v1/auth/verify-email", json={"token": verify_tok})
    assert ver_res.status_code == 200, ver_res.text

    # Token reuse must fail
    reuse_ver = client.post("/api/v1/auth/verify-email", json={"token": verify_tok})
    assert reuse_ver.status_code == 400

    # 4. Real password login issues httpOnly access/refresh cookies + readable CSRF cookie
    client.cookies.clear()
    login_res = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert login_res.status_code == 200, login_res.text
    body = login_res.json()
    assert "access_token" not in body
    assert body["email"] == email
    assert body["email_verified"] is True
    assert body["role"] == "owner"

    set_cookies = login_res.headers.get_list("set-cookie")
    access_hdr = next(h for h in set_cookies if h.startswith("footnote_access="))
    refresh_hdr = next(h for h in set_cookies if h.startswith("footnote_refresh="))
    csrf_hdr = next(h for h in set_cookies if h.startswith("footnote_csrf="))
    assert "HttpOnly" in access_hdr
    assert "samesite=lax" in access_hdr.lower()
    assert "HttpOnly" in refresh_hdr
    assert "Path=/api/v1/auth" in refresh_hdr
    assert "HttpOnly" not in csrf_hdr

    csrf_token = client.cookies.get("footnote_csrf")
    assert csrf_token

    # Cookie auth works for GET without Authorization header
    me_res = client.get("/api/v1/auth/me")
    assert me_res.status_code == 200, me_res.text
    assert me_res.json()["email"] == email

    # 5. CSRF enforcement on cookie-authenticated mutations
    no_csrf = client.post("/api/v1/clients", json={"name": "Blocked Brand", "primary_domain": "blocked.example"})
    assert no_csrf.status_code == 403
    assert "csrf" in no_csrf.text.lower()

    bad_origin = client.post(
        "/api/v1/clients",
        headers={"X-CSRF-Token": csrf_token, "Origin": "https://evil.example"},
        json={"name": "Blocked Origin", "primary_domain": "evil.example"},
    )
    assert bad_origin.status_code == 403

    ok_mut = client.post(
        "/api/v1/clients",
        headers={"X-CSRF-Token": csrf_token},
        json={"name": "Verified Brand", "primary_domain": "verified-brand.example"},
    )
    assert ok_mut.status_code == 201, ok_mut.text

    # 6. Refresh token rotation & replay detection
    old_refresh = client.cookies.get("footnote_refresh", path="/api/v1/auth")
    assert old_refresh
    ref_no_csrf = client.post("/api/v1/auth/refresh")
    assert ref_no_csrf.status_code == 403

    ref_ok = client.post("/api/v1/auth/refresh", headers={"X-CSRF-Token": csrf_token})
    assert ref_ok.status_code == 200, ref_ok.text
    new_csrf = client.cookies.get("footnote_csrf") or csrf_token

    # 7. Logout everywhere invalidates all access & refresh tokens immediately
    out_all = client.post("/api/v1/auth/logout-all", headers={"X-CSRF-Token": new_csrf})
    assert out_all.status_code == 200, out_all.text

    assert client.get("/api/v1/auth/me").status_code == 401

    # Replaying old refresh token after logout-all fails (401)
    client.cookies.set("footnote_refresh", old_refresh, path="/api/v1/auth")
    client.cookies.set("footnote_csrf", new_csrf)
    replay = client.post("/api/v1/auth/refresh", headers={"X-CSRF-Token": new_csrf})
    assert replay.status_code == 401
    client.cookies.clear()


def test_refresh_reuse_revokes_entire_session_family(client: TestClient) -> None:
    DEV_MAIL_OUTBOX.clear()
    client.cookies.clear()
    email = f"reuse_{uuid4().hex[:8]}@example.com"
    password = "Reuse-Test-Password-123!"

    assert client.post("/api/v1/auth/signup", json={"email": email, "password": password}).status_code == 201
    tok = _extract_token_from_outbox(email, "email_verify")
    assert client.post("/api/v1/auth/verify-email", json={"token": tok}).status_code == 200

    res = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert res.status_code == 200
    stolen_refresh = client.cookies.get("footnote_refresh", path="/api/v1/auth")
    csrf1 = client.cookies.get("footnote_csrf")
    assert stolen_refresh and csrf1

    # Legitimate rotation
    rot = client.post("/api/v1/auth/refresh", headers={"X-CSRF-Token": csrf1})
    assert rot.status_code == 200
    assert client.get("/api/v1/auth/me").status_code == 200
    active_access = client.cookies.get("footnote_access")
    assert active_access

    # Replay of old refresh token triggers reuse detection -> kills ALL sessions for user
    client.cookies.clear()
    client.cookies.set("footnote_refresh", stolen_refresh, path="/api/v1/auth")
    client.cookies.set("footnote_csrf", "csrf-val")
    replay = client.post("/api/v1/auth/refresh", headers={"X-CSRF-Token": "csrf-val"})
    assert replay.status_code == 401

    # Victim's prior access cookie is now also rejected due to session_version bump
    client.cookies.clear()
    client.cookies.set("footnote_access", active_access)
    assert client.get("/api/v1/auth/me").status_code == 401
    client.cookies.clear()


def test_password_reset_and_account_lockout_and_rate_limit(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    DEV_MAIL_OUTBOX.clear()
    client.cookies.clear()
    email = f"lockout_{uuid4().hex[:8]}@example.com"
    pw1 = "Initial-Pass-987!"
    pw2 = "Rotated-Pass-654!"

    assert client.post("/api/v1/auth/signup", json={"email": email, "password": pw1}).status_code == 201
    vtok = _extract_token_from_outbox(email, "email_verify")
    assert client.post("/api/v1/auth/verify-email", json={"token": vtok}).status_code == 200

    # Forgot password works generically even for unknown email
    anon_fp = client.post("/api/v1/auth/forgot-password", json={"email": "does-not-exist@example.com"})
    assert anon_fp.status_code == 200

    # 3 failed logins lock account when threshold=3
    monkeypatch.setattr(settings, "auth_lockout_threshold", 3)
    for _ in range(2):
        r = client.post("/api/v1/auth/login", json={"email": email, "password": "wrong-password"})
        assert r.status_code == 401
    r_lock = client.post("/api/v1/auth/login", json={"email": email, "password": "wrong-password"})
    assert r_lock.status_code == 423
    assert "Retry-After" in r_lock.headers

    # Correct password is still blocked while locked
    r_blocked = client.post("/api/v1/auth/login", json={"email": email, "password": pw1})
    assert r_blocked.status_code == 423

    # Password reset clears lock, revokes prior sessions, and allows login with pw2
    fp = client.post("/api/v1/auth/forgot-password", json={"email": email})
    assert fp.status_code == 200
    rtok = _extract_token_from_outbox(email, "password_reset")
    rp = client.post("/api/v1/auth/reset-password", json={"token": rtok, "new_password": pw2})
    assert rp.status_code == 200

    # Reset token cannot be reused
    assert client.post("/api/v1/auth/reset-password", json={"token": rtok, "new_password": pw1}).status_code == 400

    # Login succeeds with pw2
    ok = client.post("/api/v1/auth/login", json={"email": email, "password": pw2})
    assert ok.status_code == 200, ok.text
    client.cookies.clear()

    # Rate limit returns 429 with Retry-After when tightened
    monkeypatch.setattr(settings, "auth_rate_limit_max", 2)
    monkeypatch.setattr(settings, "auth_rate_limit_window_seconds", 60)
    rl_email = f"ratelimit_{uuid4().hex[:8]}@example.com"
    client.post("/api/v1/auth/forgot-password", json={"email": rl_email})
    client.post("/api/v1/auth/forgot-password", json={"email": rl_email})
    limited = client.post("/api/v1/auth/forgot-password", json={"email": rl_email})
    assert limited.status_code == 429
    assert int(limited.headers.get("Retry-After", "0")) >= 1


def test_signed_single_use_invitations_and_role_audit(client: TestClient) -> None:
    DEV_MAIL_OUTBOX.clear()
    client.cookies.clear()
    admin_tok = _bearer(client, "user_a@test.com")
    viewer_tok = _bearer(client, "viewer@test.com")
    client.cookies.clear()
    hdr_admin = {"Authorization": f"Bearer {admin_tok}"}

    # Viewer cannot invite users
    assert (
        client.post(
            "/api/v1/auth/invitations",
            headers={"Authorization": f"Bearer {viewer_tok}"},
            json={"email": "c@example.com", "role": "client_viewer", "client_ids": [str(CLIENT_A_ID)]},
        ).status_code
        == 403
    )

    # Operator cannot invite onto another org's client
    cross = client.post(
        "/api/v1/auth/invitations",
        headers=hdr_admin,
        json={"email": "c@example.com", "role": "client_approver", "client_ids": [str(CLIENT_B_ID)]},
    )
    assert cross.status_code == 403

    # Create valid client_approver invitation for Client A
    invite_email = f"approver_{uuid4().hex[:8]}@example.com"
    inv_res = client.post(
        "/api/v1/auth/invitations",
        headers=hdr_admin,
        json={"email": invite_email, "role": "client_approver", "client_ids": [str(CLIENT_A_ID)]},
    )
    assert inv_res.status_code == 201, inv_res.text
    inv_data = inv_res.json()
    assert inv_data["role"] == "client_approver"
    assert inv_data["invite_url"]

    invite_token = _extract_token_from_outbox(invite_email, "invitation")

    # Preview without consuming
    prev = client.get("/api/v1/auth/invitations/preview", params={"token": invite_token})
    assert prev.status_code == 200, prev.text
    assert prev.json()["role"] == "client_approver"
    assert prev.json()["email"] == invite_email

    # Expired signed token is rejected
    expired_tok = jwt.encode(
        {
            "typ": "invite",
            "iid": inv_data["id"],
            "oid": str(ORG_A_ID),
            "email": invite_email,
            "role": "client_approver",
            "jti": "expired-jti",
            "exp": int((datetime.now(UTC) - timedelta(minutes=5)).timestamp()),
        },
        settings.supabase_jwt_secret,
        algorithm="HS256",
    )
    assert (
        client.post(
            "/api/v1/auth/invitations/accept",
            json={"token": expired_tok, "password": "Valid-Password-123!"},
        ).status_code
        == 400
    )

    # Accept valid invite in fresh cookie session (role enforced server-side)
    client.cookies.clear()
    acc = client.post(
        "/api/v1/auth/invitations/accept",
        json={"token": invite_token, "password": "Approver-Pass-123!", "full_name": "Jordan Lee"},
    )
    assert acc.status_code == 200, acc.text
    acc_json = acc.json()
    assert acc_json["role"] == "client_approver"
    assert acc_json["client_ids"] == [str(CLIENT_A_ID)]
    assert acc_json["email_verified"] is True
    invited_uid = acc_json["user_id"]

    # Cookie session allows Portal /me, blocks /admin/users
    assert client.get("/api/v1/portal/me").status_code == 200
    assert client.get("/api/v1/admin/users").status_code == 403
    client.cookies.clear()

    # Replay of same single-use invite must fail (400)
    replay_inv = client.post(
        "/api/v1/auth/invitations/accept",
        json={"token": invite_token, "password": "Another-Pass-123!"},
    )
    assert replay_inv.status_code == 400

    # Role change via admin API records user.role_changed in audit_log
    chg = client.patch(
        f"/api/v1/admin/users/{invited_uid}",
        headers=hdr_admin,
        json={"role": "client_viewer", "client_ids": [str(CLIENT_A_ID)]},
    )
    assert chg.status_code == 200, chg.text
    assert chg.json()["role"] == "client_viewer"

    logs_res = client.get(
        "/api/v1/admin/audit-logs",
        headers=hdr_admin,
        params={"action": "user.role_changed"},
    )
    assert logs_res.status_code == 200, logs_res.text
    assert any(
        item["entity_id"] == invited_uid and item["meta"].get("old_role") == "client_approver"
        and item["meta"].get("new_role") == "client_viewer"
        for item in logs_res.json()["items"]
    )

    # Verify revocation prevents acceptance
    rev_email = f"revoked_{uuid4().hex[:8]}@example.com"
    rev_inv = client.post(
        "/api/v1/auth/invitations",
        headers=hdr_admin,
        json={"email": rev_email, "role": "client_viewer", "client_ids": [str(CLIENT_A_ID)]},
    )
    assert rev_inv.status_code == 201
    rev_id = rev_inv.json()["id"]
    rev_tok = _extract_token_from_outbox(rev_email, "invitation")
    assert client.post(f"/api/v1/auth/invitations/{rev_id}/revoke", headers=hdr_admin).status_code == 200
    assert (
        client.post(
            "/api/v1/auth/invitations/accept",
            json={"token": rev_tok, "password": "Should-Fail-123!"},
        ).status_code
        == 400
    )

    # Cleanup test user
    conn = psycopg2.connect(get_admin_dsn())
    conn.autocommit = True
    cur = conn.cursor()
    cur.execute("DELETE FROM auth_sessions WHERE user_id = %s", (invited_uid,))
    cur.execute("DELETE FROM client_members WHERE user_id = %s", (invited_uid,))
    cur.execute("DELETE FROM auth.users WHERE id = %s", (invited_uid,))
    conn.close()
