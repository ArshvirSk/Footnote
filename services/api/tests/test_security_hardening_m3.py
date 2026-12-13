"""Milestone 3 Hardening Tests: SSRF, Key Rotation, Log Redaction, Headers, Limits, Feeds, & RLS."""

from __future__ import annotations

import io
import json
import logging
import os
from collections.abc import Iterator
from uuid import uuid4

import httpx
import psycopg2
import pytest
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from fastapi.testclient import TestClient
from services.api.app.config import settings
from services.api.app.crypto import (
    decrypt_credentials,
    encrypt_credentials,
    get_decryption_keyring,
    needs_reencryption,
)
from services.api.app.db import engine
from services.api.app.logging import get_logger, setup_logging
from services.api.app.main import app
from services.api.app.ssrf import RobotsDisallowedError, SSRFBlockedError, safe_fetch, validate_outbound_url
from services.api.tests.conftest import CLIENT_A_ID, CLIENT_B_ID, USER_A_ID, get_admin_dsn
from services.workers.app.feeds_builder import FEEDS_BUILD_BASE


@pytest.fixture(scope="module")
def client() -> Iterator[TestClient]:
    with TestClient(app) as c:
        yield c
        assert c.portal is not None
        c.portal.call(engine.dispose)


def _token(c: TestClient, email: str = "user_a@test.com") -> str:
    res = c.post("/api/v1/auth/dev-login", json={"email": email})
    assert res.status_code == 200, res.text
    return str(res.json()["access_token"])


# ─────────────────────────────────────────────────────────────────────────────
# 1. SSRF Protection Tests
# ─────────────────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_ssrf_blocks_metadata_private_schemes_and_prod_loopback(monkeypatch: pytest.MonkeyPatch) -> None:
    blocked_urls = [
        "http://169.254.169.254/latest/meta-data/",
        "http://metadata.google.internal/computeMetadata/v1/",
        "http://[::ffff:169.254.169.254]/latest/meta-data",
        "http://10.0.0.1/admin",
        "http://172.16.5.10/internal",
        "http://192.168.1.50/router",
        "http://0.0.0.0:8000/",
        "file:///etc/passwd",
        "ftp://files.example.com/archive.zip",
        "https://user:secret@example.com/private",
    ]
    for url in blocked_urls:
        with pytest.raises(SSRFBlockedError):
            await validate_outbound_url(url, skip_dns=True)

    # Loopback is strictly blocked when ENVIRONMENT=production (even if dev flag set)
    monkeypatch.setattr(settings, "environment", "production")
    for lb in ("http://127.0.0.1:8000/health", "http://localhost:3000", "http://[::1]:8000"):
        with pytest.raises(SSRFBlockedError):
            await validate_outbound_url(lb, allow_loopback=True, skip_dns=True)
    monkeypatch.setattr(settings, "environment", "test")

    # Even in non-prod, disabling allow_loopback rejects 127.0.0.1
    with pytest.raises(SSRFBlockedError):
        await validate_outbound_url("http://127.0.0.1:8080", allow_loopback=False, skip_dns=True)


@pytest.mark.asyncio
async def test_ssrf_revalidates_redirects_limits_size_and_respects_robots() -> None:
    # 1. Redirect into cloud metadata IP is blocked BEFORE following hop 2
    seen: list[str] = []

    def redirect_to_metadata(req: httpx.Request) -> httpx.Response:
        seen.append(str(req.url))
        if str(req.url) == "https://public.example/start":
            return httpx.Response(302, headers={"Location": "http://169.254.169.254/latest/meta-data/"})
        return httpx.Response(200, text="MUST_NOT_REACH")

    with pytest.raises(SSRFBlockedError):
        await safe_fetch(
            "https://public.example/start",
            transport=httpx.MockTransport(redirect_to_metadata),
        )
    assert seen == ["https://public.example/start"]

    # 2. Infinite / excessive redirect loop aborts cleanly
    def infinite_redirects(req: httpx.Request) -> httpx.Response:
        return httpx.Response(302, headers={"Location": "https://public.example/loop"})

    with pytest.raises(SSRFBlockedError, match="max redirects"):
        await safe_fetch(
            "https://public.example/loop",
            max_redirects=2,
            transport=httpx.MockTransport(infinite_redirects),
        )

    # 3. Oversized response body is aborted cleanly
    def oversized(req: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"A" * 4096, headers={"Content-Type": "text/html"})

    with pytest.raises(SSRFBlockedError, match="byte limit"):
        await safe_fetch(
            "https://public.example/huge",
            max_bytes=1024,
            transport=httpx.MockTransport(oversized),
        )

    # 4. robots.txt Disallow is respected
    def robots_disallow(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nDisallow: /private/\n")
        return httpx.Response(200, text="secret")

    with pytest.raises(RobotsDisallowedError):
        await safe_fetch(
            "https://public.example/private/secret.html",
            respect_robots=True,
            transport=httpx.MockTransport(robots_disallow),
        )


def test_ssrf_routes_block_internal_urls(client: TestClient) -> None:
    tok = _token(client, "user_a@test.com")
    hdrs = {"Authorization": f"Bearer {tok}"}

    res = client.post(
        f"/api/v1/clients/{CLIENT_A_ID}/brand-memory/ingest",
        headers=hdrs,
        json={"kind": "url", "url": "http://169.254.169.254/latest/meta-data/"},
    )
    assert res.status_code == 400
    assert "blocked" in res.text.lower()

    # Publish target test pointing to RFC1918 VPC address is blocked cleanly
    pt = client.post(
        f"/api/v1/clients/{CLIENT_A_ID}/publish-targets",
        headers=hdrs,
        json={
            "kind": "wordpress",
            "name": "SSRF Target",
            "config": {"endpoint": "http://10.0.0.5:8080", "username": "u", "app_password": "p"},
        },
    )
    assert pt.status_code == 201
    tid = pt.json()["id"]
    test_res = client.post(f"/api/v1/clients/{CLIENT_A_ID}/publish-targets/{tid}/test", headers=hdrs)
    assert test_res.status_code == 200
    assert test_res.json()["status"] == "failed"
    assert "blocked" in test_res.json()["detail"].lower()

    client.delete(f"/api/v1/clients/{CLIENT_A_ID}/publish-targets/{tid}", headers=hdrs)


# ─────────────────────────────────────────────────────────────────────────────
# 2. Encryption Key Rotation & Re-Encrypt Job Tests
# ─────────────────────────────────────────────────────────────────────────────

def test_encryption_key_rotation_and_reencrypt_endpoint(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    old_secret = "old-rotation-key-secret-value-1111"
    new_secret = "new-rotation-key-secret-value-2222"

    # Build legacy unprefixed ciphertext encrypted under old_secret
    monkeypatch.setattr(settings, "encryption_key", old_secret)
    monkeypatch.setattr(settings, "encryption_key_id", "v1")
    monkeypatch.setattr(settings, "encryption_previous_keys", "")
    old_key_bytes = get_decryption_keyring()[0][1]
    nonce = os.urandom(12)
    payload_bytes = json.dumps({"app_password": "rotate-me-secret"}).encode("utf-8")
    legacy_blob = nonce + AESGCM(old_key_bytes).encrypt(nonce, payload_bytes, None)
    assert needs_reencryption(legacy_blob) is True

    # Rotate active key to v2 while retaining v1 in ENCRYPTION_PREVIOUS_KEYS
    monkeypatch.setattr(settings, "encryption_key", new_secret)
    monkeypatch.setattr(settings, "encryption_key_id", "v2")
    monkeypatch.setattr(settings, "encryption_previous_keys", f"v1:{old_secret}")

    # Legacy blob still decrypts cleanly via fallback keyring
    assert decrypt_credentials(legacy_blob)["app_password"] == "rotate-me-secret"
    # New ciphertexts carry version prefix v2:v2:
    new_blob = encrypt_credentials({"api_key": "fresh"})
    assert new_blob.startswith(b"v2:v2:")
    assert needs_reencryption(new_blob) is False

    # Insert a legacy publish_target row and rotate it via POST /admin/maintenance/reencrypt
    pt_id = str(uuid4())
    conn = psycopg2.connect(get_admin_dsn())
    conn.autocommit = True
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO publish_targets (id, client_id, kind, config_enc, status, name) VALUES (%s, %s, 'wordpress', %s, 'active', 'RotateTest')",
        (pt_id, str(CLIENT_A_ID), psycopg2.Binary(legacy_blob)),
    )
    conn.close()

    tok = _token(client, "user_a@test.com")
    hdrs = {"Authorization": f"Bearer {tok}"}

    dry = client.post("/api/v1/admin/maintenance/reencrypt?dry_run=true", headers=hdrs)
    assert dry.status_code == 200, dry.text
    assert dry.json()["dry_run"] is True
    assert dry.json()["reencrypted"]["publish_targets"] >= 1

    run = client.post("/api/v1/admin/maintenance/reencrypt", headers=hdrs)
    assert run.status_code == 200, run.text
    assert run.json()["reencrypted"]["publish_targets"] >= 1

    # Drop old key completely — rotated DB row must now decrypt using ONLY the new key
    monkeypatch.setattr(settings, "encryption_previous_keys", "")
    conn2 = psycopg2.connect(get_admin_dsn())
    cur2 = conn2.cursor()
    cur2.execute("SELECT config_enc FROM publish_targets WHERE id = %s", (pt_id,))
    rotated_blob = bytes(cur2.fetchone()[0])
    cur2.execute("DELETE FROM publish_targets WHERE id = %s", (pt_id,))
    conn2.commit()
    conn2.close()

    assert rotated_blob.startswith(b"v2:v2:")
    assert decrypt_credentials(rotated_blob)["app_password"] == "rotate-me-secret"


# ─────────────────────────────────────────────────────────────────────────────
# 3. Log Redaction Test
# ─────────────────────────────────────────────────────────────────────────────

def test_logs_never_emit_raw_secrets(monkeypatch: pytest.MonkeyPatch) -> None:
    buf = io.StringIO()
    monkeypatch.setattr("sys.stdout", buf)
    setup_logging("debug", environment="production")
    log = get_logger("test.redaction")

    secret_pw = "SuperSecretAppPassword9876"
    secret_bearer = "eyJhbGciOiJIUzI1NiJ9.verysecretpayload.sig123456"
    secret_sk = "sk-proj-RealSecretTokenValue9876543210"
    secret_dsn = "postgresql://postgres:TopSecretDbPass99@db.example.com:5432/app"

    log.info(
        "test_secret_handling",
        password=secret_pw,
        app_password=secret_pw,
        authorization=f"Bearer {secret_bearer}",
        dsn=secret_dsn,
        nested={"api_key": secret_sk, "tokens_in": 42},
        free_text=f"Upstream failed for {secret_sk} and Bearer {secret_bearer}",
    )

    output = buf.getvalue()
    # Restore logging handler after capture
    for h in list(logging.getLogger().handlers):
        logging.getLogger().removeHandler(h)

    assert secret_pw not in output
    assert secret_bearer not in output
    assert secret_sk not in output
    assert "TopSecretDbPass99" not in output
    assert "[REDACTED]" in output
    assert '"tokens_in": 42' in output


# ─────────────────────────────────────────────────────────────────────────────
# 4. Security Headers, Request Size Limit, & Published-Only Public Feeds Gate
# ─────────────────────────────────────────────────────────────────────────────

def test_security_headers_request_limit_and_feeds_published_only(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Security headers on normal responses
    r = client.get("/health")
    assert r.status_code == 200
    assert r.headers.get("x-content-type-options") == "nosniff"
    assert r.headers.get("x-frame-options") == "DENY"
    assert "frame-ancestors 'none'" in (r.headers.get("content-security-policy") or "")

    # HSTS is added on HTTPS / production
    r_https = client.get("/health", headers={"X-Forwarded-Proto": "https"})
    assert "max-age=31536000" in (r_https.headers.get("strict-transport-security") or "")

    # Oversized request body returns 413
    monkeypatch.setattr(settings, "max_request_body_bytes", 2048)
    big = client.post("/api/v1/auth/forgot-password", json={"email": "a@example.com", "pad": "x" * 3000})
    assert big.status_code == 413

    # Public /feeds/{cid}/{filename} rejects draft/unpublished HTML files even if present on disk
    draft_slug = f"unpublished-draft-{uuid4().hex[:8]}"
    draft_item_id = str(uuid4())
    feed_dir = (FEEDS_BUILD_BASE / str(CLIENT_A_ID)).resolve()
    feed_dir.mkdir(parents=True, exist_ok=True)
    draft_file = feed_dir / f"{draft_slug}.html"
    draft_file.write_text("<html><body>Secret Draft</body></html>", encoding="utf-8")

    conn = psycopg2.connect(get_admin_dsn())
    conn.autocommit = True
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO content_items (id, client_id, slug, type, status) VALUES (%s, %s, %s, 'article', 'drafting')",
        (draft_item_id, str(CLIENT_A_ID), draft_slug),
    )

    try:
        denied = client.get(f"/feeds/{CLIENT_A_ID}/{draft_slug}.html")
        assert denied.status_code == 404

        # Publish the item -> now public route serves 200
        cur.execute("UPDATE content_items SET status = 'published' WHERE id = %s", (draft_item_id,))
        ok = client.get(f"/feeds/{CLIENT_A_ID}/{draft_slug}.html")
        assert ok.status_code == 200
        assert "Secret Draft" in ok.text
        assert "frame-ancestors 'none'" in (ok.headers.get("content-security-policy") or "")
    finally:
        cur.execute("DELETE FROM content_items WHERE id = %s", (draft_item_id,))
        conn.close()
        if draft_file.exists():
            draft_file.unlink()


# ─────────────────────────────────────────────────────────────────────────────
# 5. Postgres Non-Bypass Role (footnote_app) RLS Defense-in-Depth Test
# ─────────────────────────────────────────────────────────────────────────────

def test_footnote_app_non_bypass_rls_enforces_tenant_boundary() -> None:
    conn = psycopg2.connect(get_admin_dsn())
    conn.autocommit = False
    cur = conn.cursor()
    try:
        cur.execute("SELECT rolbypassrls FROM pg_roles WHERE rolname = 'footnote_app'")
        row = cur.fetchone()
        assert row is not None and row[0] is False, "footnote_app role must have NOBYPASSRLS"

        cur.execute("SELECT set_config('request.jwt.claim.sub', %s, true)", (str(USER_A_ID),))
        cur.execute("SET LOCAL ROLE footnote_app")

        cur.execute("SELECT count(*) FROM clients WHERE id = %s", (str(CLIENT_A_ID),))
        assert cur.fetchone()[0] == 1
        cur.execute("SELECT count(*) FROM clients WHERE id = %s", (str(CLIENT_B_ID),))
        assert cur.fetchone()[0] == 0
    finally:
        conn.rollback()
        conn.close()
