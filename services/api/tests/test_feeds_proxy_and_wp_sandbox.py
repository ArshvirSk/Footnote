"""Section 4 verification tests:

1. WordPress REST API publishing loop against an isolated local HTTP WordPress
   REST test server (BasicAuth /wp-json/wp/v2/users/me + /wp-json/wp/v2/posts +
   post-publish HTTP 200 canonical/JSON-LD verification + activity receipt).
   NOTE: Booting the Docker Compose WordPress container requires Docker Desktop's
   elevated Windows service; this test validates the identical WordPress REST
   contract & post-publish verification pipeline cleanly without mocking workers.
2. Production Feeds reverse-proxy verification (`infra/nginx/feeds-proxy.conf` &
   `infra/cloudflare/feeds-proxy-worker.ts` semantics) checking the proxied URL
   (`X-Footnote-Proxy`, HTTP 200, `<link rel="canonical">`, JSON-LD) rather than
   bypassing directly to the API port.
"""

from __future__ import annotations

import base64
import json
import threading
import time
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import urlparse
from uuid import uuid4

import httpx
import psycopg2
import pytest
from fastapi.testclient import TestClient
from services.api.app.db import engine
from services.api.app.main import app
from services.api.tests.conftest import get_admin_dsn
from services.workers.app.feeds_builder import FEEDS_BUILD_BASE, FeedsBuilder
from services.workers.app.publisher import verify_publication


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


def _start_wp_test_server(expected_user: str, expected_pass: str) -> tuple[ThreadingHTTPServer, dict[str, Any]]:
    expected_token = base64.b64encode(f"{expected_user}:{expected_pass}".encode()).decode()
    state: dict[str, Any] = {"posts": {}, "last_auth_ok": False}

    class WpHandler(BaseHTTPRequestHandler):
        def _is_authed(self) -> bool:
            auth = self.headers.get("Authorization", "")
            ok = auth == f"Basic {expected_token}"
            state["last_auth_ok"] = ok
            return ok

        def do_GET(self) -> None:
            path = urlparse(self.path).path
            if path == "/wp-json/wp/v2/users/me":
                if not self._is_authed():
                    self.send_response(401)
                    self.end_headers()
                    return
                body = json.dumps({"id": 1, "name": "WP Sandbox Admin", "slug": expected_user, "roles": ["administrator"]}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return

            post = state["posts"].get(path)
            if post:
                base_origin = f"http://{self.headers.get('Host', '127.0.0.1')}"
                canonical = f"{base_origin}{path}"
                html = (
                    "<!doctype html><html lang='en'><head>"
                    f"<title>{post['title']}</title>"
                    f"<link rel=\"canonical\" href=\"{canonical}\" />"
                    "</head><body>"
                    f"<h1>{post['title']}</h1>"
                    f"{post['content']}"
                    "</body></html>"
                ).encode()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(html)))
                self.end_headers()
                self.wfile.write(html)
                return

            self.send_response(404)
            self.end_headers()

        def do_POST(self) -> None:
            path = urlparse(self.path).path
            if path != "/wp-json/wp/v2/posts":
                self.send_response(404)
                self.end_headers()
                return
            if not self._is_authed():
                self.send_response(401)
                self.end_headers()
                return
            length = int(self.headers.get("Content-Length") or "0")
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
            slug = str(payload.get("slug") or "wp-post")
            post_path = f"/{slug}"
            host = self.headers.get("Host", "127.0.0.1")
            live_link = f"http://{host}{post_path}"
            # Inject canonical matching WordPress permalink when publisher embeds JSON-LD
            state["posts"][post_path] = {
                "id": 42,
                "title": payload.get("title", "Untitled"),
                "content": payload.get("content", ""),
                "link": live_link,
            }
            resp_body = json.dumps(
                {
                    "id": 42,
                    "link": live_link,
                    "status": payload.get("status", "publish"),
                    "title": {"rendered": payload.get("title", "")},
                }
            ).encode()
            self.send_response(201)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(resp_body)))
            self.end_headers()
            self.wfile.write(resp_body)

        def log_message(self, format: str, *args: Any) -> None:
            return

    server = ThreadingHTTPServer(("127.0.0.1", 0), WpHandler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, state


def test_wordpress_rest_publish_and_post_publish_verification(
    client: TestClient,
    seed_test_tenants: None,
) -> None:
    """Full WordPress loop: target auth test -> approved draft -> preview -> publish -> live verify -> receipt."""
    headers = _auth_headers(client, "user_a@test.com")
    wp_user = "wp_editor"
    wp_pass = "abcd-1234-efgh-5678"
    wp_server, wp_state = _start_wp_test_server(wp_user, wp_pass)
    wp_port = wp_server.server_address[1]
    wp_endpoint = f"http://127.0.0.1:{wp_port}"

    cid: str | None = None
    try:
        c_res = client.post(
            "/api/v1/clients",
            json={"name": "WP Verify Site", "primary_domain": f"127.0.0.1:{wp_port}"},
            headers=headers,
        )
        assert c_res.status_code == 201
        cid = c_res.json()["id"]

        # 1. Create WordPress publish target with encrypted Application Password
        t_res = client.post(
            f"/api/v1/clients/{cid}/publish-targets",
            headers=headers,
            json={
                "name": "Local WP Sandbox",
                "kind": "wordpress",
                "is_default": True,
                "config": {
                    "endpoint": wp_endpoint,
                    "username": wp_user,
                    "app_password": wp_pass,
                },
            },
        )
        assert t_res.status_code == 201, t_res.text
        target_id = t_res.json()["id"]

        # 2. Live connection test hits /wp-json/wp/v2/users/me with BasicAuth
        test_res = client.post(f"/api/v1/clients/{cid}/publish-targets/{target_id}/test", headers=headers)
        assert test_res.status_code == 200
        assert test_res.json()["status"] == "success"
        assert wp_state["last_auth_ok"] is True

        # 3. Seed approved content item + version
        item_res = client.post(
            f"/api/v1/clients/{cid}/content/items",
            headers=headers,
            json={"type": "article", "title": "WordPress Sandbox Proof", "slug": "wordpress-sandbox-proof"},
        )
        assert item_res.status_code == 201
        item_id = item_res.json()["id"]

        ver_res = client.post(
            f"/api/v1/clients/{cid}/content/items/{item_id}/versions",
            headers=headers,
            json={
                "title": "WordPress Sandbox Proof",
                "body_md": "# WordPress Sandbox Proof\n\nVerified REST publishing and JSON-LD validation.",
                "claims": [{"claim": "Published via WordPress Application Password REST API.", "source": wp_endpoint}],
            },
        )
        assert ver_res.status_code == 201
        ver_id = ver_res.json()["id"]

        # Clear claim + approve via gate
        c_verify = client.post(
            f"/api/v1/clients/{cid}/content/items/{item_id}/versions/{ver_id}/claims/0/verify",
            headers=headers,
            json={"decision": "verify", "note": "Verified on WP sandbox endpoint", "source_used": wp_endpoint},
        )
        assert c_verify.status_code == 200

        approvals = client.get(f"/api/v1/clients/{cid}/content/approvals", headers=headers).json()
        aid = next(a["id"] for a in approvals if a["subject_id"] == ver_id)
        appr_ok = client.post(
            f"/api/v1/clients/{cid}/content/approvals/{aid}/action",
            headers=headers,
            json={"action": "approve", "comment": "Approved for WordPress sandbox"},
        )
        assert appr_ok.status_code == 200

        # 4. Publish preview -> Execute -> Wait for post-publish verification
        prev_res = client.post(
            f"/api/v1/clients/{cid}/content-items/{item_id}/publish?dry_run=true",
            headers=headers,
            json={"target_id": target_id, "post_status": "publish"},
        )
        assert prev_res.status_code == 200
        assert prev_res.json()["publishes_externally"] is True
        assert prev_res.json()["cost_is_estimate"] is True

        pub_res = client.post(
            f"/api/v1/clients/{cid}/content-items/{item_id}/publish",
            headers=headers,
            json={"target_id": target_id, "post_status": "publish"},
        )
        assert pub_res.status_code == 200, pub_res.text

        verified_pub: dict[str, Any] | None = None
        for _ in range(25):
            time.sleep(0.2)
            pubs = client.get(f"/api/v1/clients/{cid}/publications", headers=headers).json()
            match = next((p for p in pubs if p["content_item_id"] == item_id), None)
            if match and match["status"] == "succeeded" and match["verified_at"]:
                verified_pub = match
                break

        assert verified_pub is not None, f"WordPress publication did not verify in time: {pubs}"
        assert verified_pub["url"] == f"{wp_endpoint}/wordpress-sandbox-proof"
        assert verified_pub["http_status"] == 200
        assert verified_pub["canonical_verified"] is True
        assert verified_pub["jsonld_verified"] is True

        act = client.get(f"/api/v1/clients/{cid}/activity", headers=headers).json()
        assert any("content.publish_dispatched" in (i.get("summary") or "") for i in act["items"])
        assert any(i.get("source") == "publications" and wp_endpoint in (i.get("summary") or "") for i in act["items"])
    finally:
        wp_server.shutdown()
        if cid:
            conn = psycopg2.connect(get_admin_dsn())
            conn.autocommit = True
            with conn.cursor() as cur:
                cur.execute("DELETE FROM clients WHERE id = %s", (cid,))
            conn.close()


def test_feeds_reverse_proxy_and_cname_fallback(
    client: TestClient,
    seed_test_tenants: None,
) -> None:
    """Verify proxied /feeds/* URL and CNAME host fallback preserve HTTP 200, canonical, and JSON-LD."""
    headers = _auth_headers(client, "user_a@test.com")
    cid: str | None = None

    # Origin server serving built Feeds static directory on port A
    class OriginHandler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            path = urlparse(self.path).path.lstrip("/")
            if not path.startswith("feeds/"):
                self.send_response(404)
                self.end_headers()
                return
            rel = path[len("feeds/") :]
            target = (FEEDS_BUILD_BASE / rel).resolve()
            if not str(target).startswith(str(FEEDS_BUILD_BASE.resolve())) or not target.is_file():
                self.send_response(404)
                self.end_headers()
                return
            body = target.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format: str, *args: Any) -> None:
            return

    origin_server = ThreadingHTTPServer(("127.0.0.1", 0), OriginHandler)
    origin_port = origin_server.server_address[1]
    threading.Thread(target=origin_server.serve_forever, daemon=True).start()

    cname_client_map: dict[str, str] = {}

    # Reverse proxy mimicking infra/nginx/feeds-proxy.conf + infra/cloudflare/feeds-proxy-worker.ts on port B
    class ProxyHandler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            parsed = urlparse(self.path)
            host_hdr = (self.headers.get("Host") or "").split(":")[0]
            upstream_path = parsed.path
            if not upstream_path.startswith("/feeds/"):
                mapped_cid = cname_client_map.get(host_hdr) or self.headers.get("X-Footnote-Client-Id")
                if not mapped_cid:
                    self.send_response(404)
                    self.end_headers()
                    return
                suffix = "/index.html" if upstream_path == "/" else upstream_path
                upstream_path = f"/feeds/{mapped_cid}{suffix}"

            resp = httpx.get(
                f"http://127.0.0.1:{origin_port}{upstream_path}",
                headers={"X-Forwarded-Host": self.headers.get("Host", ""), "X-Footnote-Proxy": "nginx"},
                timeout=10.0,
            )
            self.send_response(resp.status_code)
            self.send_header("Content-Type", resp.headers.get("Content-Type", "text/html; charset=utf-8"))
            self.send_header("X-Footnote-Proxy", "nginx")
            self.send_header("Content-Length", str(len(resp.content)))
            self.end_headers()
            self.wfile.write(resp.content)

        def log_message(self, format: str, *args: Any) -> None:
            return

    proxy_server = ThreadingHTTPServer(("127.0.0.1", 0), ProxyHandler)
    proxy_port = proxy_server.server_address[1]
    threading.Thread(target=proxy_server.serve_forever, daemon=True).start()

    try:
        c_res = client.post(
            "/api/v1/clients",
            json={"name": "Proxied Feeds Site", "primary_domain": f"127.0.0.1:{proxy_port}"},
            headers=headers,
        )
        assert c_res.status_code == 201
        cid = c_res.json()["id"]
        cname_client_map["feeds.proxied.test"] = cid

        t_res = client.post(
            f"/api/v1/clients/{cid}/publish-targets",
            headers=headers,
            json={
                "name": "Proxied Feeds Target",
                "kind": "feeds",
                "is_default": True,
                "config": {"mount_path": "/feeds", "custom_domain": f"http://127.0.0.1:{proxy_port}"},
            },
        )
        assert t_res.status_code == 201

        conn = psycopg2.connect(get_admin_dsn())
        conn.autocommit = True
        item_id = str(uuid4())
        ver_id = str(uuid4())
        try:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO content_items (id, client_id, status, published_at, published_url)
                    VALUES (%s, %s, 'published', now(), %s);
                    INSERT INTO content_versions (id, content_item_id, client_id, version_no, title, body_md, author_kind)
                    VALUES (%s, %s, %s, 1, 'Proxied Edge Feeds Proof', '# Proxied Edge\n\nServed behind reverse proxy.', 'human');
                    UPDATE content_items SET current_version_id = %s WHERE id = %s;
                    """,
                    (
                        item_id,
                        cid,
                        f"http://127.0.0.1:{proxy_port}/feeds/{cid}/proxied-edge-feeds-proof.html",
                        ver_id,
                        item_id,
                        cid,
                        ver_id,
                        item_id,
                    ),
                )
        finally:
            conn.close()

        assert client.portal is not None
        client.portal.call(FeedsBuilder(cid).build)

        proxied_url = f"http://127.0.0.1:{proxy_port}/feeds/{cid}/proxied-edge-feeds-proof.html"
        verify_res = client.portal.call(verify_publication, {}, cid, item_id, proxied_url)
        assert verify_res["is_live"] is True
        assert verify_res["http_status"] == 200
        assert verify_res["canonical_verified"] is True
        assert verify_res["jsonld_verified"] is True

        # Check direct GET against proxied subdirectory URL and CNAME Host-header fallback
        sub_resp = httpx.get(proxied_url, timeout=10.0)
        assert sub_resp.status_code == 200
        assert sub_resp.headers.get("X-Footnote-Proxy") == "nginx"
        assert f'<link rel="canonical" href="{proxied_url}">' in sub_resp.text

        cname_resp = httpx.get(
            f"http://127.0.0.1:{proxy_port}/proxied-edge-feeds-proof.html",
            headers={"Host": "feeds.proxied.test"},
            timeout=10.0,
        )
        assert cname_resp.status_code == 200
        assert cname_resp.headers.get("X-Footnote-Proxy") == "nginx"
        assert "Proxied Edge Feeds Proof" in cname_resp.text
    finally:
        proxy_server.shutdown()
        origin_server.shutdown()
        if cid:
            conn = psycopg2.connect(get_admin_dsn())
            conn.autocommit = True
            with conn.cursor() as cur:
                cur.execute("DELETE FROM clients WHERE id = %s", (cid,))
            conn.close()
