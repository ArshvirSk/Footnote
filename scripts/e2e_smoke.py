"""End-to-end non-demo smoke verification for Footnote (Track C & D).

Exercises the three core loops against a running API server:
1. Collection preview & strict non-mock invariant in non-demo mode
2. Audit crawl -> dev-fix draft -> ignore-without-reason rejection -> live HTTP verify
3. Gap -> brief -> draft -> unverified claims 409 block -> verify/waive claims with
   source_used -> approve -> publish preview -> Hosted Feeds HTTP 200 live publish +
   canonical/JSON-LD verification -> gap transition to verified_published -> persisted
   server-side receipts in /websites/{cid}/activity.

Fails loudly (non-zero exit) if any non-demo run emits mock data or if any step fails.
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import urlparse

import asyncpg
import httpx
from dotenv import load_dotenv

load_dotenv(".env")

API_BASE = os.getenv("FOOTNOTE_API_URL", "http://127.0.0.1:8000/api/v1").rstrip("/")
DEV_EMAIL = os.getenv("FOOTNOTE_SMOKE_EMAIL", "operator@footnote.dev")


class _ToggleState:
    fixed: bool = False


def _make_handler(state: _ToggleState) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            path = urlparse(self.path).path
            if path == "/robots.txt":
                body = b"User-agent: *\nAllow: /\n"
                self.send_response(200)
                self.send_header("Content-Type", "text/plain; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return

            meta_desc = (
                '<meta name="description" content="Smoke test domain verified meta description for audit recovery.">'
                if state.fixed
                else ""
            )
            html = (
                "<!doctype html><html lang='en'><head>"
                "<meta charset='utf-8'>"
                "<title>Smoke Test Brand — Verified Audit Target</title>"
                f"{meta_desc}"
                "</head><body><h1>Smoke Test Brand</h1><p>Content for Footnote smoke audit verification.</p></body></html>"
            ).encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(html)))
            self.end_headers()
            self.wfile.write(html)

        def log_message(self, format: str, *args: Any) -> None:
            return

    return Handler


def _db_url() -> str:
    raw = os.getenv("DATABASE_URL_UNPOOLED") or os.getenv("DATABASE_URL_SYNC") or os.getenv("DATABASE_URL") or ""
    if not raw:
        raise RuntimeError("DATABASE_URL / DATABASE_URL_UNPOOLED must be configured for smoke setup/teardown")
    return raw.replace("postgresql+asyncpg://", "postgresql://")


async def _insert_open_gap(cid: str, pid: str) -> str:
    conn = await asyncpg.connect(_db_url())
    try:
        gap_id = await conn.fetchval(
            """
            INSERT INTO gaps (client_id, prompt_id, gap_type, details, status)
            VALUES ($1, $2, 'absent', $3::jsonb, 'open')
            RETURNING id::text
            """,
            cid,
            pid,
            json.dumps(
                {
                    "engine": "chatgpt",
                    "prompt_text": "What is Smoke Test Brand?",
                    "competitors": ["RivalCo"],
                    "brand_mentions": 0,
                    "brand_citations": 0,
                }
            ),
        )
        return str(gap_id)
    finally:
        await conn.close()


async def _fetch_gap_row(gap_id: str) -> dict[str, Any]:
    conn = await asyncpg.connect(_db_url())
    try:
        row = await conn.fetchrow(
            "SELECT status, published_content_id::text AS published_content_id, verified_at FROM gaps WHERE id = $1",
            gap_id,
        )
        return dict(row) if row else {}
    finally:
        await conn.close()


async def _delete_client(cid: str) -> None:
    conn = await asyncpg.connect(_db_url())
    try:
        await conn.execute("DELETE FROM clients WHERE id = $1", cid)
    finally:
        await conn.close()


def _assert(cond: bool, msg: str) -> None:
    if not cond:
        raise AssertionError(msg)


def main() -> int:
    state = _ToggleState()
    server = ThreadingHTTPServer(("127.0.0.1", 0), _make_handler(state))
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    client_id: str | None = None
    try:
        with httpx.Client(timeout=45.0) as http:
            # Authenticate
            auth = http.post(f"{API_BASE}/auth/dev-login", json={"email": DEV_EMAIL})
            _assert(auth.status_code == 200, f"dev-login failed: {auth.status_code} {auth.text}")
            token = auth.json()["access_token"]
            hdrs = {"Authorization": f"Bearer {token}"}

            # Create isolated non-demo client
            c_resp = http.post(
                f"{API_BASE}/clients",
                json={"name": f"E2E Smoke {int(time.time())}", "primary_domain": f"127.0.0.1:{port}"},
                headers=hdrs,
            )
            _assert(c_resp.status_code == 201, f"create client failed: {c_resp.status_code} {c_resp.text}")
            client_data = c_resp.json()
            _assert(client_data.get("is_demo") is False, f"Smoke client must not be demo: {client_data}")
            client_id = str(client_data["id"])
            print(f"[smoke] created non-demo client {client_id}")

            # ── Loop 1: Collection preview + non-demo non-mock invariant ─────────────
            p_resp = http.post(
                f"{API_BASE}/clients/{client_id}/prompts",
                json={"text": "What is Smoke Test Brand compliance telemetry?", "engines": ["chatgpt"]},
                headers=hdrs,
            )
            _assert(p_resp.status_code in (200, 201), f"create prompt failed: {p_resp.status_code} {p_resp.text}")
            prompt_id = str(p_resp.json()["id"])

            col_prev = http.post(
                f"{API_BASE}/clients/{client_id}/collection/run?dry_run=true",
                json={"engines": ["chatgpt"], "k": 1, "mock": False},
                headers=hdrs,
            )
            _assert(col_prev.status_code == 200, f"collection preview failed: {col_prev.status_code} {col_prev.text}")
            prev_json = col_prev.json()
            _assert(prev_json.get("cost_is_estimate") is True, f"preview missing cost_is_estimate: {prev_json}")
            _assert(
                prev_json.get("counts", {}).get("mode") == "live API",
                f"non-mock preview did not report live API mode: {prev_json}",
            )

            col_run = http.post(
                f"{API_BASE}/clients/{client_id}/collection/run",
                json={"engines": ["chatgpt"], "k": 1, "mock": False},
                headers=hdrs,
            )
            _assert(col_run.status_code == 202, f"collection run failed: {col_run.status_code} {col_run.text}")
            # Wait briefly for in-process run record completion and inspect raw answers
            answers: list[dict[str, Any]] = []
            for _ in range(10):
                time.sleep(0.4)
                ans_resp = http.get(f"{API_BASE}/clients/{client_id}/prompts/{prompt_id}/answers", headers=hdrs)
                _assert(ans_resp.status_code == 200, f"list answers failed: {ans_resp.status_code}")
                answers = ans_resp.json()
                if answers and all(a.get("status") in ("succeeded", "failed") for a in answers):
                    break

            for ans in answers:
                label = str(ans.get("model_label") or "")
                raw_json = ans.get("raw_json") or {}
                _assert(not label.endswith("-mock"), f"LOUD FAIL: non-demo run emitted mock model_label={label}")
                _assert(raw_json.get("mock") is not True, f"LOUD FAIL: non-demo run emitted raw_json.mock=true: {ans}")
            print(f"[smoke] loop 1 OK: preview estimate verified; {len(answers)} non-demo answer(s) free of mock data")

            # ── Loop 2: Audit crawl -> dev brief -> ignore guard -> live HTTP verify ─
            audit_resp = http.post(
                f"{API_BASE}/clients/{client_id}/audits",
                json={"url": f"http://127.0.0.1:{port}/"},
                headers=hdrs,
            )
            _assert(audit_resp.status_code == 201, f"start audit failed: {audit_resp.status_code} {audit_resp.text}")

            issues_resp = http.get(f"{API_BASE}/clients/{client_id}/fix/issues", headers=hdrs)
            _assert(issues_resp.status_code == 200, f"list issues failed: {issues_resp.status_code}")
            issues = issues_resp.json().get("issues", [])
            desc_issue = next((i for i in issues if i.get("rule_or_type") == "missing_description"), None)
            _assert(desc_issue is not None, f"expected missing_description finding on local audit page, got: {issues}")
            issue_key = desc_issue["issue_key"]

            bad_ignore = http.post(
                f"{API_BASE}/clients/{client_id}/fix/issues/{issue_key}/mark",
                json={"status": "ignored", "reason": ""},
                headers=hdrs,
            )
            _assert(
                bad_ignore.status_code in (400, 422),
                f"ignore without reason must fail, got {bad_ignore.status_code}: {bad_ignore.text}",
            )

            draft_prev = http.post(
                f"{API_BASE}/clients/{client_id}/fix/issues/{issue_key}/draft?dry_run=true",
                headers=hdrs,
            )
            _assert(draft_prev.status_code == 200 and draft_prev.json().get("cost_is_estimate") is True, "draft preview failed")

            draft_exec = http.post(
                f"{API_BASE}/clients/{client_id}/fix/issues/{issue_key}/draft",
                headers=hdrs,
            )
            _assert(draft_exec.status_code == 200 and draft_exec.json().get("snippet_code"), f"dev draft failed: {draft_exec.text}")

            # Apply actual fix on target page and re-verify
            state.fixed = True
            verify_resp = http.post(
                f"{API_BASE}/clients/{client_id}/fix/issues/{issue_key}/verify",
                headers=hdrs,
            )
            _assert(verify_resp.status_code == 200, f"verify fix failed: {verify_resp.status_code} {verify_resp.text}")
            _assert(
                verify_resp.json().get("verification_result") == "verified_fixed"
                and verify_resp.json().get("after_status") == "fixed",
                f"expected verification_result='verified_fixed', got: {verify_resp.json()}",
            )
            print(f"[smoke] loop 2 OK: audit finding {issue_key} verified 'fixed' on live target, empty ignore blocked ({bad_ignore.status_code})")

            # ── Loop 3: Gap -> Brief -> Draft -> Claims -> Approve -> Feeds Publish ──
            gap_id = asyncio.run(_insert_open_gap(client_id, prompt_id))
            issues_after_gap = http.get(f"{API_BASE}/clients/{client_id}/fix/issues", headers=hdrs).json().get("issues", [])
            gap_issue = next((i for i in issues_after_gap if i.get("issue_key") == f"gap:{gap_id}"), None)
            _assert(gap_issue is not None, "inserted open gap missing from /fix/issues")
            _assert(
                gap_issue.get("action_label") == "Create brief for this gap",
                f"unexpected gap CTA label: {gap_issue.get('action_label')} in {gap_issue}",
            )

            brief_resp = http.post(
                f"{API_BASE}/clients/{client_id}/content/briefs",
                json={
                    "title": "Smoke Test Compliance Guide",
                    "angle": "Provide verified documentation and canonical schema",
                    "prompt_ids": [prompt_id],
                    "gap_ids": [gap_id],
                    "sources": [f"http://127.0.0.1:{port}/"],
                },
                headers=hdrs,
            )
            _assert(brief_resp.status_code == 201, f"create brief failed: {brief_resp.status_code} {brief_resp.text}")
            brief_id = brief_resp.json()["id"]

            item_resp = http.post(
                f"{API_BASE}/clients/{client_id}/content/items",
                json={
                    "brief_id": brief_id,
                    "type": "article",
                    "title": "Smoke Test Compliance Guide",
                    "slug": "smoke-test-compliance-guide",
                    "prompt_ids": [prompt_id],
                },
                headers=hdrs,
            )
            _assert(item_resp.status_code == 201, f"create content item failed: {item_resp.status_code} {item_resp.text}")
            item_id = item_resp.json()["id"]

            ver_resp = http.post(
                f"{API_BASE}/clients/{client_id}/content/items/{item_id}/versions",
                json={
                    "title": "Smoke Test Compliance Guide",
                    "body_md": "# Smoke Test Compliance Guide\n\nVerified compliance facts backed by first-party records.",
                    "claims": [
                        {"claim": "Operates deterministic JSON-LD validation.", "source": f"http://127.0.0.1:{port}/"},
                        {"claim": "Supports multi-engine tracking metrics.", "source": f"http://127.0.0.1:{port}/"},
                    ],
                },
                headers=hdrs,
            )
            _assert(ver_resp.status_code == 201, f"create version failed: {ver_resp.status_code} {ver_resp.text}")
            version_id = ver_resp.json()["id"]

            approvals = http.get(f"{API_BASE}/clients/{client_id}/content/approvals", headers=hdrs).json()
            appr = next((a for a in approvals if str(a.get("subject_id")) == str(version_id)), None)
            _assert(appr is not None, f"pending approval missing for version {version_id}")
            approval_id = appr["id"]

            # Approval MUST fail with 409 while claims are unverified
            blocked_approve = http.post(
                f"{API_BASE}/clients/{client_id}/content/approvals/{approval_id}/action",
                json={"action": "approve", "comment": "Premature attempt"},
                headers=hdrs,
            )
            _assert(
                blocked_approve.status_code == 409,
                f"expected 409 when approving with unverified claims, got {blocked_approve.status_code}: {blocked_approve.text}",
            )

            # Verify claim 0 and waive claim 1 with source_used
            c0 = http.post(
                f"{API_BASE}/clients/{client_id}/content/items/{item_id}/versions/{version_id}/claims/0/verify",
                json={"decision": "verify", "note": "Verified against homepage source", "source_used": f"http://127.0.0.1:{port}/"},
                headers=hdrs,
            )
            _assert(c0.status_code == 200 and c0.json().get("source_used") == f"http://127.0.0.1:{port}/", f"claim 0 verify failed: {c0.text}")

            c1 = http.post(
                f"{API_BASE}/clients/{client_id}/content/items/{item_id}/versions/{version_id}/claims/1/verify",
                json={"decision": "waive", "note": "Descriptive product overview waived", "source_used": "Internal spec"},
                headers=hdrs,
            )
            _assert(c1.status_code == 200 and c1.json().get("unverified_remaining") == 0, f"claim 1 waive failed: {c1.text}")

            ok_approve = http.post(
                f"{API_BASE}/clients/{client_id}/content/approvals/{approval_id}/action",
                json={"action": "approve", "comment": "Claims verified and approved for Hosted Feeds"},
                headers=hdrs,
            )
            _assert(ok_approve.status_code == 200 and ok_approve.json().get("new_status") == "approved", f"approve failed: {ok_approve.text}")

            # Configure Hosted Feeds publish target
            parsed_api = urlparse(API_BASE)
            api_origin = f"{parsed_api.scheme}://{parsed_api.netloc}"
            target_resp = http.post(
                f"{API_BASE}/clients/{client_id}/publish-targets",
                json={
                    "kind": "feeds",
                    "name": "Smoke Hosted Feeds",
                    "is_default": True,
                    "config": {"mount_path": "/feeds", "custom_domain": api_origin},
                },
                headers=hdrs,
            )
            _assert(target_resp.status_code == 201, f"create feeds target failed: {target_resp.status_code} {target_resp.text}")
            target_id = target_resp.json()["id"]

            pub_prev = http.post(
                f"{API_BASE}/clients/{client_id}/content-items/{item_id}/publish?dry_run=true",
                json={"target_id": target_id},
                headers=hdrs,
            )
            _assert(pub_prev.status_code == 200 and pub_prev.json().get("publishes_externally") is True, f"publish preview failed: {pub_prev.text}")

            pub_exec = http.post(
                f"{API_BASE}/clients/{client_id}/content-items/{item_id}/publish",
                json={"target_id": target_id},
                headers=hdrs,
            )
            _assert(pub_exec.status_code == 200, f"publish failed: {pub_exec.status_code} {pub_exec.text}")

            verified_pub: dict[str, Any] | None = None
            for _ in range(25):
                time.sleep(0.3)
                pubs = http.get(f"{API_BASE}/clients/{client_id}/publications", headers=hdrs).json()
                match = next((p for p in pubs if str(p.get("content_item_id")) == str(item_id)), None)
                if match and match.get("status") == "succeeded" and match.get("verified_at"):
                    verified_pub = match
                    break
            _assert(verified_pub is not None, f"publication did not verify within timeout: {pubs}")
            _assert(verified_pub.get("http_status") == 200, f"unexpected http_status: {verified_pub}")
            _assert(verified_pub.get("canonical_verified") is True, f"canonical_verified false: {verified_pub}")
            _assert(verified_pub.get("jsonld_verified") is True, f"jsonld_verified false: {verified_pub}")

            live_get = http.get(str(verified_pub["url"]))
            _assert(live_get.status_code == 200, f"live published URL did not return 200: {live_get.status_code}")
            _assert('<link rel="canonical"' in live_get.text, "live Feeds HTML missing canonical link")
            _assert("application/ld+json" in live_get.text, "live Feeds HTML missing JSON-LD script")

            # Gap must have moved cleanly to verified_published (not won without >=2d real collection runs)
            gap_row = asyncio.run(_fetch_gap_row(gap_id))
            _assert(
                gap_row.get("status") == "verified_published",
                f"expected gap status='verified_published' after publish, got: {gap_row}",
            )

            # Verify server-side receipts persisted in /clients/{cid}/activity
            act_resp = http.get(f"{API_BASE}/clients/{client_id}/activity", headers=hdrs)
            _assert(act_resp.status_code == 200, f"activity fetch failed: {act_resp.status_code}")
            act_items = act_resp.json().get("items", [])
            actions_seen = {a.get("action") for a in act_items}
            _assert(len(act_items) >= 4, f"expected persisted receipts in activity, got {len(act_items)}: {actions_seen}")
            print(
                f"[smoke] loop 3 OK: gap->brief->draft->claims->approve->Feeds HTTP 200 "
                f"({verified_pub['url']}), gap='verified_published', {len(act_items)} receipts persisted"
            )
            return 0
    finally:
        server.shutdown()
        if client_id:
            try:
                asyncio.run(_delete_client(client_id))
                print(f"[smoke] cleaned up test client {client_id}")
            except Exception as exc:  # pragma: no cover
                print(f"[smoke] warning: cleanup failed for {client_id}: {exc}", file=sys.stderr)


if __name__ == "__main__":
    raise SystemExit(main())
