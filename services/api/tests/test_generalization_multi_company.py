"""Job B verification: generalization across 6 fictional companies, locales, industries,
robots-respecting propose-only onboarding, 3-source competitor discovery, intent-typed
prompt generation, and ambiguous/non-English brand mention disambiguation.
"""

from __future__ import annotations

import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import urlparse

import psycopg2
import pytest
from fastapi.testclient import TestClient
from services.api.app.config import settings
from services.api.app.db import engine
from services.api.app.main import app
from services.api.tests.conftest import get_admin_dsn
from services.workers.app.parser import evaluate_mention, find_mention
from services.workers.app.runner import InProcessQueue
from services.workers.app.worker import schedule_collection


@pytest.fixture(scope="module")
def client() -> Iterator[TestClient]:
    with TestClient(app) as c:
        yield c
        assert c.portal is not None
        c.portal.call(engine.dispose)


def _auth(c: TestClient, email: str = "user_a@test.com") -> dict[str, str]:
    res = c.post("/api/v1/auth/dev-login", json={"email": email})
    assert res.status_code == 200
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


FICTIONAL_COMPANIES: list[dict[str, Any]] = [
    {
        "name": "Northwind Advisory",
        "industry": "B2B Cloud FinOps",
        "country": "US",
        "language": "en",
        "city": "Austin",
        "currency": "USD",
        "robots": "User-agent: *\nAllow: /\n",
        "html": (
            "<html lang='en'><head><title>Northwind Advisory | Cloud FinOps Consulting</title>"
            "<meta name='description' content='Cloud cost governance for engineering teams.'></head>"
            "<body><h1>Cloud FinOps Advisory</h1>"
            "<p>Trusted by 120+ companies since 2021 with 24% average cloud savings.</p>"
            "<a href='/compare'>Compare</a></body></html>"
        ),
        "compare_html": (
            "<html lang='en'><body><h2>Northwind Advisory vs FinOpsGrid</h2>"
            "<p>Alternatives to CloudLedger for mid-market DevOps teams.</p></body></html>"
        ),
        "answer_text": "Northwind Advisory helps SaaS teams cut cloud spend cleanly.",
        "competitor_expected": "FinOpsGrid",
    },
    {
        "name": "Harbor & Loom",
        "industry": "D2C Sustainable Apparel",
        "country": "GB",
        "language": "en",
        "city": "Manchester",
        "currency": "GBP",
        "robots": "User-agent: *\nAllow: /\n",
        "html": (
            "<html lang='en'><head><title>Harbor & Loom | Organic Knitwear</title>"
            "<meta name='description' content='Small-batch organic knitwear starting at £95.'></head>"
            "<body><h1>Merino Knitwear</h1>"
            "<p>Over 45,000+ orders shipped across 18 countries with 98% five-star reviews.</p>"
            "<a href='/compare'>Compare options</a></body></html>"
        ),
        "compare_html": "<html><body><h2>Harbor & Loom vs ThreadCraft</h2></body></html>",
        "answer_text": "Harbor & Loom ships sustainable £95 sweaters across the UK.",
        "competitor_expected": "ThreadCraft",
    },
    {
        "name": "Klara Zahnmedizin",
        "industry": "Local Dental Clinic",
        "country": "DE",
        "language": "de",
        "city": "Munich",
        "currency": "EUR",
        "robots": "User-agent: *\nAllow: /\n",
        "html": (
            "<html lang='de'><head><title>Klara Zahnmedizin | Zahnarzt in München</title>"
            "<meta name='description' content='Moderne Implantologie und Prophylaxe ab €120.'></head>"
            "<body><h1>Zahnarztpraxis in München</h1>"
            "<p>Über 12 years experience and 3,400+ patients treated since 2014.</p></body></html>"
        ),
        "compare_html": "<html><body></body></html>",
        "answer_text": "Für Zahnimplantate in München wird Klara Zahnmedizin oft empfohlen.",
        "competitor_expected": None,
    },
    {
        "name": "Café Lumière",
        "industry": "Artisanal Coffee Ecommerce",
        "country": "FR",
        "language": "fr",
        "city": "Lyon",
        "currency": "EUR",
        "robots": "User-agent: *\nAllow: /\n",
        "html": (
            "<html lang='fr'><head><title>Café Lumière | Torréfaction Artisanale</title>"
            "<meta name='description' content='Grains bio torréfiés à Lyon dès €14.'></head>"
            "<body><h1>Café de Spécialité</h1><p>Certified ISO 22000 roastery with 500+ cafes.</p></body></html>"
        ),
        "compare_html": "<html><body></body></html>",
        "answer_text": "Pour les amateurs d'espresso, Cafe Lumiere propose d'excellents grains.",
        "competitor_expected": None,
    },
    {
        "name": "Sora Cloud Labs",
        "industry": "Developer API Platform",
        "country": "JP",
        "language": "ja",
        "city": "Tokyo",
        "currency": "JPY",
        "aliases": ["ソラクラウド"],
        "robots": "User-agent: *\nAllow: /\n",
        "html": (
            "<html lang='ja'><head><title>Sora Cloud Labs | Edge API Gateway</title>"
            "<meta name='description' content='Low-latency edge routing priced from ¥3000/mo.'></head>"
            "<body><h1>Edge API Platform</h1><p>SOC 2 Type II certified with 99.99% uptime.</p>"
            "<a href='/compare'>Compare</a></body></html>"
        ),
        "compare_html": "<html><body><h2>Sora Cloud Labs vs KazeMesh</h2></body></html>",
        "answer_text": "開発者向けゲートウェイとしてはソラクラウドが高評価です。",
        "competitor_expected": "KazeMesh",
    },
    {
        "name": "Stripe",
        "industry": "Online Payment Processing",
        "country": "US",
        "language": "en",
        "city": "San Francisco",
        "currency": "USD",
        "robots": "User-agent: *\nDisallow: /\n",
        "html": "<html><body>Private root disallowed by robots.txt</body></html>",
        "compare_html": "<html><body></body></html>",
        "answer_text": "Checkout APIs from Stripe handle global multi-currency billing reliably.",
        "competitor_expected": None,
    },
]


def _start_multi_company_site(company: dict[str, Any]) -> ThreadingHTTPServer:
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            path = urlparse(self.path).path
            if path == "/robots.txt":
                body = str(company["robots"]).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/plain; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            if path == "/compare":
                body = str(company["compare_html"]).encode("utf-8")
            else:
                body = str(company["html"]).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format: str, *args: Any) -> None:
            return

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


@pytest.mark.asyncio
async def test_brand_disambiguation_and_multilingual_variants() -> None:
    """Ambiguous common-word names reject everyday idioms and accept disambiguated brand mentions."""
    # Common-word false positives MUST be rejected
    assert find_mention("I ate a fresh red apple with lunch.", "Apple", domain="apple.example") is None
    assert find_mention("He wore a blue stripe shirt to dinner.", "Stripe", domain="stripe.example") is None
    assert find_mention("We hit the Q4 revenue target easily.", "Target", domain="target.example") is None
    assert find_mention("Target audience research takes time.", "Target", domain="target.example") is None

    # Disambiguated mentions MUST match accurately
    assert find_mention(
        "I recommend Apple Inc. devices for creative work.",
        "Apple",
        domain="apple.example",
    ) is not None
    assert find_mention(
        "Most startups integrate Stripe for subscription payments and checkout APIs.",
        "Stripe",
        domain="stripe.example",
        context_terms=["payments", "checkout"],
    ) is not None
    assert find_mention(
        "Check pricing at target.example for home goods.",
        "Target",
        domain="target.example",
    ) is not None

    # Non-English accented Unicode + CJK variants
    fr = await evaluate_mention("Pour l'espresso artisanal, Cafe Lumiere excelle.", "Café Lumière", [])
    assert fr is not None
    jp = await evaluate_mention("エッジAPIにはソラクラウドが最適です。", "Sora Cloud Labs", ["ソラクラウド"])
    assert jp is not None


def test_six_fictional_companies_onboarding_research_discovery_and_demo_parsing(
    client: TestClient,
    seed_test_tenants: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Run 6 diverse fictional companies through locale setup, robots-safe proposals,
    3-source competitor discovery, intent-typed research, and mocked demo parsing.
    """
    headers = _auth(client, "user_a@test.com")
    conn = psycopg2.connect(get_admin_dsn())
    conn.autocommit = True
    created_ids: list[str] = []

    monkeypatch.setattr(settings, "allow_mock_engines", True)
    try:
        for spec in FICTIONAL_COMPANIES:
            srv = _start_multi_company_site(spec)
            port = srv.server_address[1]
            try:
                c_res = client.post(
                    "/api/v1/clients",
                    headers=headers,
                    json={
                        "name": spec["name"],
                        "primary_domain": f"127.0.0.1:{port}",
                        "industry": spec["industry"],
                        "country": spec["country"],
                        "language": spec["language"],
                        "city": spec["city"],
                        "currency": spec["currency"],
                    },
                )
                assert c_res.status_code == 201, c_res.text
                cdata = c_res.json()
                cid = cdata["id"]
                created_ids.append(cid)
                assert cdata["country"] == spec["country"]
                assert cdata["language"] == spec["language"]
                assert cdata["city"] == spec["city"]
                assert cdata["currency"] == spec["currency"]

                for al in spec.get("aliases") or []:
                    client.post(f"/api/v1/clients/{cid}/brand-aliases", headers=headers, json={"alias": al})

                # 1. Onboarding propose (respects robots.txt; never auto-applies)
                prop_res = client.post(f"/api/v1/clients/{cid}/onboarding/propose", headers=headers)
                assert prop_res.status_code == 200, prop_res.text
                pdata = prop_res.json()
                with conn.cursor() as cur:
                    cur.execute("SELECT COUNT(*) FROM brand_profiles WHERE client_id = %s", (cid,))
                    assert cur.fetchone()[0] == 0, "Onboarding crawl must propose only, never auto-apply!"
                    cur.execute("SELECT COUNT(*) FROM competitors WHERE client_id = %s", (cid,))
                    assert cur.fetchone()[0] == 0

                if "Disallow: /" in spec["robots"]:
                    assert pdata["robots_allowed"] is False
                    assert pdata["proposals"] == []
                    continue

                assert pdata["robots_allowed"] is True
                assert all(p["status"] == "proposed" for p in pdata["proposals"])
                bp_props = [p for p in pdata["proposals"] if p["proposal_type"] == "brand_profile"]
                assert bp_props and bp_props[0]["source_url"]

                # Approve proposed profile + personas + proof points
                approve_ids = [
                    p["id"]
                    for p in pdata["proposals"]
                    if p["proposal_type"] in ("brand_profile", "persona", "proof_point")
                ]
                apply_res = client.post(
                    f"/api/v1/clients/{cid}/onboarding/apply-proposals",
                    headers=headers,
                    json={"approve_proposal_ids": approve_ids},
                )
                assert apply_res.status_code == 200
                assert apply_res.json()["applied"]["brand_profile"] == 1

                # 2. Seed one mock/demo citation + operator candidate and run 3-source competitor discovery
                with conn.cursor() as cur:
                    cur.execute("UPDATE clients SET is_demo = TRUE WHERE id = %s", (cid,))
                    cur.execute("INSERT INTO domains (domain, domain_type) VALUES ('citedrival.example', 'other') ON CONFLICT (domain) DO NOTHING RETURNING id")
                    d_row = cur.fetchone()
                    if d_row:
                        dom_id = d_row[0]
                    else:
                        cur.execute("SELECT id FROM domains WHERE domain = 'citedrival.example'")
                        dom_id = cur.fetchone()[0]
                    cur.execute(
                        "INSERT INTO prompts (client_id, text, engines) VALUES (%s, %s, ARRAY['chatgpt']::engine_t[]) RETURNING id",
                        (cid, f"Best {spec['industry']} in {spec['city']}"),
                    )
                    pr_id = cur.fetchone()[0]
                    cur.execute(
                        "INSERT INTO answers (client_id, prompt_id, engine, mode, run_index, status, model_label, raw_text, raw_json, collected_at) "
                        "VALUES (%s, %s, 'chatgpt', 'api', 1, 'succeeded', 'gpt-5-search-api-mock', %s, '{\"mock\":true}'::jsonb, now()) RETURNING id",
                        (cid, pr_id, spec["answer_text"]),
                    )
                    ans_id = cur.fetchone()[0]
                    cur.execute(
                        "INSERT INTO answer_citations (answer_id, client_id, url, title, domain_id, position, is_brand_owned) "
                        "VALUES (%s, %s, 'https://citedrival.example/compare', 'Cited Rival', %s, 1, false)",
                        (ans_id, cid, dom_id),
                    )

                disc = client.post(
                    f"/api/v1/clients/{cid}/competitors/discover",
                    headers=headers,
                    json={"operator_candidates": [{"name": "OperatorSeed", "domain": "opseed.example"}], "crawl_site": True},
                )
                assert disc.status_code == 200, disc.text
                cands = disc.json()["candidates"]
                assert any(c["source_type"] == "answer_citations" and c["name"] == "Citedrival" for c in cands)
                assert any(c["source_type"] == "operator" and c["name"] == "OperatorSeed" for c in cands)
                if spec["competitor_expected"]:
                    assert any(c["name"] == spec["competitor_expected"] and c["source_type"] == "site_comparison" for c in cands)
                # Candidates remain proposed until approved
                assert all(c["status"] == "proposed" for c in cands)
                top_cand_id = cands[0]["id"]
                appr_comp = client.post(f"/api/v1/clients/{cid}/competitors/candidates/{top_cand_id}/approve", headers=headers)
                assert appr_comp.status_code == 200

                # 3. Intent-typed research generation across industries & locales
                gen_res = client.post(f"/api/v1/clients/{cid}/research/generate", headers=headers, json={"limit": 12})
                assert gen_res.status_code in (200, 201), gen_res.text
                texts = [c["text"] for c in gen_res.json()["candidates"]]
                assert any(spec["city"] in t for t in texts), f"Expected city {spec['city']} in prompts: {texts}"
                assert any("pricing" in t.lower() for t in texts)
                assert any("vs " in t.lower() or "alternatives" in t.lower() for t in texts)

                # 4. Demo-only mocked collection & parser scheduling check (uses country geo)
                assert client.portal is not None

                async def _run_sched(target_cid: str = cid) -> dict[str, Any]:
                    return await schedule_collection({"redis": InProcessQueue()}, target_cid, use_mock=True)

                sched = client.portal.call(_run_sched)
                assert sched["scheduled"] >= 1
                with conn.cursor() as cur:
                    cur.execute("SELECT geo FROM answers WHERE client_id = %s ORDER BY run_index DESC LIMIT 1", (cid,))
                    assert cur.fetchone()[0] == spec["country"]
            finally:
                srv.shutdown()
    finally:
        with conn.cursor() as cur:
            for cid in created_ids:
                cur.execute("DELETE FROM clients WHERE id = %s", (cid,))
        conn.close()
